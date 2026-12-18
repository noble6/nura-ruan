// SPDX-License-Identifier: BSD-3-Clause
/*
 * Stand-in for the GPR transport of AudioReach graph services. Every command
 * is appended to a capture file instead of going to a DSP, with the
 * out-of-band payload it points at, and is answered with success so the
 * graph service layer carries on as it would on a device.
 *
 * Capture record: u32 magic 'GPRC', u32 opcode, u32 dst_port, u32 token,
 * u32 inband_len, u32 oob_len, inband bytes, oob bytes.
 */
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "gpr_api.h"
#include "gpr_api_inline.h"
#include "gpr_packet.h"

#define APM_CMD_GRAPH_OPEN			0x01001000
#define APM_CMD_GET_CFG				0x01001007
#define APM_CMD_SHARED_MEM_MAP_REGIONS		0x0100100C
#define APM_CMD_GET_SPF_STATE			0x01001021
#define AMDB_CMD_LOAD_MODULES			0x01001020
#define APM_CMD_RSP_GET_CFG			0x02001000
#define APM_CMD_RSP_SHARED_MEM_MAP_REGIONS	0x02001001
#define APM_CMD_RSP_GET_SPF_STATE		0x02001007
#define AMDB_CMD_RSP_LOAD_MODULES		0x02001008

#define MAX_PORTS 64

struct port {
	uint32_t id;
	gpr_callback_fn_t cb;
	void *data;
};

static struct port ports[MAX_PORTS];
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static FILE *cap;
static uint32_t next_handle = 0x1000;

struct pending {
	gpr_packet_t *pkt;
	struct pending *next;
};
static struct pending *queue;
static pthread_cond_t qcond = PTHREAD_COND_INITIALIZER;
static pthread_t worker;
static int running;

static gpr_packet_t *make_packet(uint32_t opcode, const gpr_packet_t *req,
				 const void *payload, uint32_t len)
{
	uint32_t hdr = GPR_PKT_HEADER_BYTE_SIZE_V;
	gpr_packet_t *p = calloc(1, hdr + len + 8);

	p->header = GPR_SET_FIELD(GPR_PKT_VERSION, GPR_PKT_VERSION_V) |
		    GPR_SET_FIELD(GPR_PKT_HEADER_SIZE, GPR_PKT_HEADER_WORD_SIZE_V) |
		    GPR_SET_FIELD(GPR_PKT_PACKET_SIZE, hdr + len);
	p->src_domain_id = req->dst_domain_id;
	p->dst_domain_id = req->src_domain_id;
	p->src_port = req->dst_port;
	p->dst_port = req->src_port;
	p->token = req->token;
	p->opcode = opcode;
	if (len)
		memcpy((uint8_t *)p + hdr, payload, len);
	return p;
}

static void deliver(gpr_packet_t *p)
{
	gpr_callback_fn_t cb = NULL;
	void *data = NULL;

	pthread_mutex_lock(&lock);
	for (int i = 0; i < MAX_PORTS; i++)
		if (ports[i].cb && ports[i].id == p->dst_port) {
			cb = ports[i].cb;
			data = ports[i].data;
		}
	pthread_mutex_unlock(&lock);

	if (cb)
		cb(p, data);	/* the receiver frees it with __gpr_cmd_free */
	else
		free(p);
}

static void *work(void *arg)
{
	(void)arg;
	pthread_mutex_lock(&lock);
	while (running) {
		while (!queue && running)
			pthread_cond_wait(&qcond, &lock);
		while (queue) {
			struct pending *e = queue;

			queue = e->next;
			pthread_mutex_unlock(&lock);
			usleep(2000);
			deliver(e->pkt);
			free(e);
			pthread_mutex_lock(&lock);
		}
	}
	pthread_mutex_unlock(&lock);
	return NULL;
}

static void respond(gpr_packet_t *p)
{
	struct pending *e = calloc(1, sizeof(*e)), **t;

	e->pkt = p;
	pthread_mutex_lock(&lock);
	for (t = &queue; *t; t = &(*t)->next)
		;
	*t = e;
	pthread_cond_signal(&qcond);
	pthread_mutex_unlock(&lock);
}

uint32_t gpr_init(void)
{
	const char *path = getenv("FAKEGPR_CAPTURE");

	cap = fopen(path ? path : "gpr-capture.bin", "wb");
	running = 1;
	pthread_create(&worker, NULL, work, NULL);
	return AR_EOK;
}

uint32_t gpr_init_domain(uint32_t domain_id)
{
	(void)domain_id;
	return gpr_init();
}

uint32_t gpr_deinit(void)
{
	pthread_mutex_lock(&lock);
	running = 0;
	pthread_cond_signal(&qcond);
	pthread_mutex_unlock(&lock);
	pthread_join(worker, NULL);
	if (cap)
		fclose(cap);
	cap = NULL;
	return AR_EOK;
}

uint32_t __gpr_cmd_register(uint32_t src_port, gpr_callback_fn_t fn, void *data)
{
	pthread_mutex_lock(&lock);
	for (int i = 0; i < MAX_PORTS; i++)
		if (!ports[i].cb) {
			ports[i].id = src_port;
			ports[i].cb = fn;
			ports[i].data = data;
			break;
		}
	pthread_mutex_unlock(&lock);
	return AR_EOK;
}

uint32_t __gpr_cmd_deregister(uint32_t src_port)
{
	pthread_mutex_lock(&lock);
	for (int i = 0; i < MAX_PORTS; i++)
		if (ports[i].cb && ports[i].id == src_port)
			ports[i].cb = NULL;
	pthread_mutex_unlock(&lock);
	return AR_EOK;
}

uint32_t __gpr_cmd_is_shared_mem_supported(uint32_t dest_domain_id, bool_t *supported)
{
	(void)dest_domain_id;
	*supported = TRUE;
	return AR_EOK;
}

uint32_t __gpr_cmd_get_gpr_packet_info(gpr_cmd_gpr_packet_pool_info_t *args)
{
	args->bytes_per_min_size_packet = 512;
	args->num_min_size_packets = 100;
	args->bytes_per_max_size_packet = 4096;
	args->num_max_size_packets = 20;
	return AR_EOK;
}

uint32_t __gpr_cmd_alloc_ext(gpr_cmd_alloc_ext_t *a)
{
	uint32_t hdr = GPR_PKT_HEADER_BYTE_SIZE_V;
	gpr_packet_t *p = calloc(1, hdr + a->payload_size + 8);

	p->header = GPR_SET_FIELD(GPR_PKT_VERSION, GPR_PKT_VERSION_V) |
		    GPR_SET_FIELD(GPR_PKT_HEADER_SIZE, GPR_PKT_HEADER_WORD_SIZE_V) |
		    GPR_SET_FIELD(GPR_PKT_PACKET_SIZE, hdr + a->payload_size);
	p->src_domain_id = a->src_domain_id;
	p->src_port = a->src_port;
	p->dst_domain_id = a->dst_domain_id;
	p->dst_port = a->dst_port;
	p->client_data = a->client_data;
	p->token = a->token;
	p->opcode = a->opcode;
	*a->ret_packet = p;
	return AR_EOK;
}

uint32_t __gpr_cmd_free(gpr_packet_t *packet)
{
	free(packet);
	return AR_EOK;
}

static int is_apm_oob(uint32_t op)
{
	if (op >= 0x0100101E && op <= 0x01001022 && op != 0x01001021)
		return 1;	/* AMDB register, deregister, load, unload */
	/* any APM command whose header names a mapped buffer */
	return op >= 0x01001000 && op <= 0x0100100B;
}

uint32_t __gpr_cmd_async_send(gpr_packet_t *p)
{
	uint32_t hdr = GPR_PKT_GET_HEADER_BYTE_SIZE(p->header);
	uint32_t len = GPR_PKT_GET_PACKET_BYTE_SIZE(p->header) - hdr;
	const uint8_t *pl = (const uint8_t *)p + hdr;
	const void *oob = NULL;
	uint32_t oob_len = 0;

	if (is_apm_oob(p->opcode) && len >= 16) {
		const uint32_t *h = (const uint32_t *)pl;
		uint64_t addr = ((uint64_t)h[1] << 32) | h[0];

		if (h[2] && addr) {
			oob = (const void *)(uintptr_t)addr;
			oob_len = h[3];
		}
	}

	if (cap) {
		uint32_t rec[6] = { 0x43525047, p->opcode, p->dst_port, p->token,
				    len, oob_len };

		fwrite(rec, sizeof(rec), 1, cap);
		fwrite(pl, 1, len, cap);
		if (oob_len)
			fwrite(oob, 1, oob_len, cap);
		fflush(cap);
	}

	switch (p->opcode) {
	case APM_CMD_SHARED_MEM_MAP_REGIONS: {
		uint32_t h = next_handle++;

		respond(make_packet(APM_CMD_RSP_SHARED_MEM_MAP_REGIONS, p, &h, 4));
		break;
	}
	case APM_CMD_GET_SPF_STATE: {
		uint32_t ready = 1;

		respond(make_packet(APM_CMD_RSP_GET_SPF_STATE, p, &ready, 4));
		break;
	}
	case APM_CMD_GET_CFG: {
		/* Echo the in-band part with status 0; out-of-band data stays as sent. */
		uint32_t rsp[2] = { 0, 0 };

		respond(make_packet(APM_CMD_RSP_GET_CFG, p, rsp, sizeof(rsp)));
		break;
	}
	case AMDB_CMD_LOAD_MODULES: {
		uint32_t z[4] = { 0 };

		respond(make_packet(AMDB_CMD_RSP_LOAD_MODULES, p, z, sizeof(z)));
		break;
	}
	default: {
		uint32_t rsp[2] = { p->opcode, 0 };

		respond(make_packet(GPR_IBASIC_RSP_RESULT, p, rsp, sizeof(rsp)));
		break;
	}
	}

	free(p);
	return AR_EOK;
}
