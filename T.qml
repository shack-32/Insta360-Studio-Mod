import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

Rectangle {
    id: root
    implicitHeight: 102
    color: "#1e1f22"
    radius: 8

    property bool bgScanDisabled: false
    property bool debugLogEnabled: false

    function refreshState() {
        var xhr = new XMLHttpRequest()
        xhr.open("GET", "http://127.0.0.1:8999/nothumb", true)
        xhr.onreadystatechange = function() {
            if (xhr.readyState === 4 && xhr.status === 200) {
                try {
                    var data = JSON.parse(xhr.responseText)
                    if (data.disabled !== undefined) {
                        root.bgScanDisabled = !!data.disabled
                    }
                } catch(e) {}
            }
        }
        xhr.send()

        var xhr2 = new XMLHttpRequest()
        xhr2.open("GET", "http://127.0.0.1:8999/debug/toggle", true)
        xhr2.onreadystatechange = function() {
            if (xhr2.readyState === 4 && xhr2.status === 200) {
                try {
                    var data2 = JSON.parse(xhr2.responseText)
                    if (data2.capturing !== undefined) {
                        root.debugLogEnabled = !!data2.capturing
                    }
                } catch(e) {}
            }
        }
        xhr2.send()
    }

    function setState(disabled) {
        root.bgScanDisabled = disabled
        var xhr = new XMLHttpRequest()
        xhr.open("GET", "http://127.0.0.1:8999/nothumb?disabled=" + (disabled ? "1" : "0"), true)
        xhr.send()
    }

    function setDebugLogState(enabled) {
        root.debugLogEnabled = enabled
        var xhr = new XMLHttpRequest()
        xhr.open("GET", "http://127.0.0.1:8999/debug/toggle?enabled=" + (enabled ? "1" : "0"), true)
        xhr.onreadystatechange = function() {
            if (xhr.readyState === 4 && xhr.status === 200) {
                try {
                    var data = JSON.parse(xhr.responseText)
                    if (data.capturing !== undefined) {
                        root.debugLogEnabled = !!data.capturing
                    }
                } catch(e) {}
            }
        }
        xhr.send()
    }

    Component.onCompleted: refreshState()

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        anchors.topMargin: 6
        anchors.bottomMargin: 6
        spacing: 6

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            Text {
                Layout.fillWidth: true
                text: "Disable Thumbnails & Waveforms"
                color: "#e0e0e0"
                font.pixelSize: 12
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }

            CheckBox {
                id: noThumbCheck
                checked: root.bgScanDisabled
                padding: 0
                onToggled: {
                    root.setState(checked)
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            Text {
                Layout.fillWidth: true
                text: "Export Debug Logging"
                color: "#e0e0e0"
                font.pixelSize: 12
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }

            CheckBox {
                id: debugLogCheck
                checked: root.debugLogEnabled
                padding: 0
                onToggled: {
                    root.setDebugLogState(checked)
                }
            }
        }

        Button {
            Layout.fillWidth: true
            implicitHeight: 26
            text: "Open Export Debug Window"
            onClicked: Qt.openUrlExternally("http://127.0.0.1:8999/debug")
        }
    }
}
