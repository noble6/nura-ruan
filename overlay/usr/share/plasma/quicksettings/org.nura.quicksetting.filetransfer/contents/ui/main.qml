// SPDX-License-Identifier: GPL-2.0-or-later

import QtQuick
import org.kde.plasma.private.mobileshell.quicksettingsplugin as QS
import org.kde.plasma.plasma5support as P5Support

QS.QuickSetting {
    id: root

    property bool mtp: false
    property bool busy: false

    text: i18n("File transfer")
    icon: "phone-symbolic"
    status: busy ? i18n("Switching...")
                 : (mtp ? i18n("Files shared over USB") : i18n("Off"))
    enabled: mtp

    P5Support.DataSource {
        id: runner
        engine: "executable"
        connectedSources: []
        onNewData: (source, data) => {
            if (source.endsWith(" get")) {
                root.mtp = data["stdout"].trim() === "mtp";
            } else {
                root.busy = false;
                runner.connectSource("/usr/libexec/nura-usb-mode get");
            }
            disconnectSource(source);
        }
    }

    Timer {
        interval: 5000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: runner.connectSource("/usr/libexec/nura-usb-mode get")
    }

    function toggle() {
        if (busy)
            return;
        busy = true;
        mtp = !mtp;
        runner.connectSource("/usr/libexec/nura-usb-mode " + (mtp ? "mtp" : "normal"));
    }
}
