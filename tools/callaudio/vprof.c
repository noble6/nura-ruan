// SPDX-License-Identifier: BSD-3-Clause
/*
 * Drive AudioReach graph services offline against a device ACDB.
 *
 *   vprof list ACDB [WORKSPACE] [KEY...]
 *       print every graph key vector in the ACDB that contains all KEYs
 *   vprof open ACDB WORKSPACE GKV [CKV]
 *       open, prepare and start that graph; the GPR transport in use records
 *       the commands. GKV and CKV are "key=value,key=value" in hex.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "gsl_intf.h"

static int add_file(struct gsl_acdb_data_files *f, const char *path)
{
	struct gsl_acdb_file *e = &f->acdbFiles[f->num_files++];

	snprintf(e->fileName, sizeof(e->fileName), "%s", path);
	e->fileNameLen = strlen(e->fileName);
	return 0;
}

static int init(const char *acdb, const char *ws)
{
	static struct gsl_acdb_data_files files;
	struct gsl_init_data id = { 0 };
	int rc;

	memset(&files, 0, sizeof(files));
	add_file(&files, acdb);
	if (ws && *ws)
		add_file(&files, ws);
	id.acdb_files = &files;
	id.max_num_ready_checks = 1;
	id.ready_check_interval_ms = 10;
	rc = gsl_init(&id);
	if (rc)
		fprintf(stderr, "gsl_init: %d\n", rc);
	return rc;
}

static struct gsl_key_vector *parse_kv(const char *s)
{
	struct gsl_key_vector *kv = calloc(1, sizeof(*kv));
	char *dup = strdup(s), *tok, *save = NULL;

	kv->kvp = calloc(32, sizeof(*kv->kvp));
	for (tok = strtok_r(dup, ",", &save); tok; tok = strtok_r(NULL, ",", &save)) {
		char *eq = strchr(tok, '=');

		if (!eq)
			continue;
		kv->kvp[kv->num_kvps].key = strtoul(tok, NULL, 16);
		kv->kvp[kv->num_kvps].value = strtoul(eq + 1, NULL, 16);
		kv->num_kvps++;
	}
	free(dup);
	return kv;
}

static int cmd_list(int argc, char **argv)
{
	uint32_t keys[16];
	uint32_t n = 0;
	struct gsl_key_vector_list l = { 0 };
	uint8_t *p;
	int rc;

	for (int i = 4; i < argc && n < 16; i++)
		keys[n++] = strtoul(argv[i], NULL, 16);

	rc = gsl_get_supported_gkvs(keys, n, &l);
	if (rc) {
		fprintf(stderr, "size query: %d\n", rc);
		return 1;
	}
	l.key_vector_list = calloc(1, l.list_size);
	rc = gsl_get_supported_gkvs(keys, n, &l);
	if (rc) {
		fprintf(stderr, "list query: %d\n", rc);
		return 1;
	}

	p = (uint8_t *)l.key_vector_list;
	for (uint32_t i = 0; i < l.num_key_vectors; i++) {
		struct gsl_key_vector_array *a = (void *)p;
		struct gsl_key_vector kv = { a->num_keys, a->kvp };
		char alias[256] = "";
		uint32_t alen = sizeof(alias);

		for (uint32_t k = 0; k < a->num_keys; k++)
			printf("%s%08x=%08x", k ? "," : "", a->kvp[k].key, a->kvp[k].value);
		if (!gsl_get_graph_alias(&kv, alias, &alen))
			printf("  # %s", alias);
		printf("\n");
		p += sizeof(*a) + a->num_keys * sizeof(a->kvp[0]);
	}
	return 0;
}

static int cmd_open(int argc, char **argv)
{
	struct gsl_key_vector *gkv, *ckv = NULL;
	gsl_handle_t h = NULL;
	int rc;

	if (argc < 5)
		return 2;
	gkv = parse_kv(argv[4]);
	if (argc > 5)
		ckv = parse_kv(argv[5]);

	rc = gsl_open(gkv, ckv, &h);
	fprintf(stderr, "gsl_open: %d\n", rc);
	if (rc)
		return 1;
	rc = gsl_ioctl(h, GSL_CMD_PREPARE, NULL, 0);
	fprintf(stderr, "prepare: %d\n", rc);
	rc = gsl_ioctl(h, GSL_CMD_START, NULL, 0);
	fprintf(stderr, "start: %d\n", rc);
	usleep(100000);
	gsl_ioctl(h, GSL_CMD_STOP, NULL, 0);
	gsl_close(h);
	return 0;
}

int main(int argc, char **argv)
{
	int rc;

	if (argc < 4) {
		fprintf(stderr, "usage: vprof list|open ACDB WORKSPACE ...\n");
		return 2;
	}
	if (init(argv[2], argv[3]))
		return 1;
	if (!strcmp(argv[1], "list"))
		rc = cmd_list(argc, argv);
	else
		rc = cmd_open(argc, argv);
	gsl_deinit();
	return rc;
}
