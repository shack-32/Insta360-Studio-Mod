import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

Rectangle {
    id: root
    implicitHeight: 40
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

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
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
}
