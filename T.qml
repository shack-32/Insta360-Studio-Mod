import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

Rectangle {
    id: root
    implicitHeight: 74
    color: "#1e1f22"
    radius: 8

    property bool bgScanDisabled: false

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
    }

    function setState(disabled) {
        root.bgScanDisabled = disabled
        var xhr = new XMLHttpRequest()
        xhr.open("GET", "http://127.0.0.1:8999/nothumb?disabled=" + (disabled ? "1" : "0"), true)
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

        Button {
            Layout.fillWidth: true
            implicitHeight: 26
            text: "Open Export Debug Window"
            onClicked: Qt.openUrlExternally("http://127.0.0.1:8999/debug")
        }
    }
}
