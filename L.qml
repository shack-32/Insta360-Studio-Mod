import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

Item {
    id: root
    property var viewModel: null

    implicitWidth: mainCol.implicitWidth
    implicitHeight: mainCol.implicitHeight

    property var lutFiles: []
    property var lutLabels: []
    property int activeIndex: 0
    property int hoveredIndex: -1
    property int lutIntensity: 100
    property int gridColumns: 4
    property bool hasCustomThumbnail: false
    property bool isCapturingThumb: false
    property bool isSwitching: false
    property real previewVersion: 0

    function getVm() {
        if (root.viewModel) return root.viewModel
        var p = root.parent
        while (p) {
            if (p.viewModel !== undefined && p.viewModel !== null) {
                return p.viewModel
            }
            p = p.parent
        }
        return null
    }

    function cleanLutName(raw) {
        var n = raw || ""
        return n.replace(/^\[F\]\s*/, "")
    }

    function isFilterLut(raw) {
        return /^\[F\]\s*/.test(raw || "")
    }

    function cardThumbHeight() {
        if (root.gridColumns === 1) return 118
        if (root.gridColumns === 2) return 72
        if (root.gridColumns === 3) return 52
        return 36
    }

    function gridViewportHeight() {
        if (root.gridColumns === 1) return 260
        if (root.gridColumns === 2) return 215
        if (root.gridColumns === 3) return 195
        return 185
    }

    // Color gradient palette for thumbnail swatches (fallback before image loads)
    readonly property var colorPalette: [
        ["#2b5876", "#4e4376"],
        ["#141E30", "#243B55"],
        ["#8A2387", "#E94057"],
        ["#1f4037", "#99f2c8"],
        ["#0f2027", "#2c5364"],
        ["#4b6cb7", "#182848"],
        ["#40E0D0", "#FF8C00"],
        ["#f857a6", "#ff5858"],
        ["#00b09b", "#96c93d"],
        ["#59C173", "#a17fe0"],
        ["#30E8CA", "#FF007F"],
        ["#000428", "#004e92"],
        ["#3E5151", "#DECBA4"],
        ["#5614B0", "#DBD65C"],
        ["#e65c00", "#F9D423"],
        ["#ED4264", "#FFEDBC"],
        ["#FF512F", "#DD2476"],
        ["#232526", "#414345"],
        ["#4568DC", "#B06AB3"],
        ["#F3904F", "#3B4371"],
        ["#1D976C", "#93F9B9"],
        ["#EB5757", "#000000"],
        ["#0575E6", "#00F260"],
        ["#780206", "#061161"],
        ["#CC95C0", "#DBD4B4"],
        ["#74ebd5", "#ACB6E5"],
        ["#FFE000", "#799F0C"],
        ["#ffe259", "#ffa751"],
        ["#00c6ff", "#0072ff"],
        ["#B993D6", "#8CA6DB"],
        ["#f12711", "#f5af19"],
        ["#11998e", "#38ef7d"],
        ["#FC5C7D", "#6A82FB"],
        ["#108dc7", "#ef8e38"],
        ["#c21500", "#ffc500"],
        ["#614385", "#516395"],
        ["#02AAB0", "#00CDAC"],
        ["#e9d362", "#333333"]
    ]

    function getGradientColors(idx) {
        var p = colorPalette[idx % colorPalette.length]
        return { c1: p[0], c2: p[1] }
    }

    function refreshLutList() {
        if (root.isSwitching) return
        var xhr = new XMLHttpRequest()
        xhr.open("GET", "http://127.0.0.1:8999/list", true)
        xhr.onreadystatechange = function() {
            if (xhr.readyState === 4 && xhr.status === 200) {
                if (root.isSwitching) return
                try {
                    var data = JSON.parse(xhr.responseText)
                    var labelsChanged = JSON.stringify(root.lutLabels) !== JSON.stringify(data.labels)
                    var filesChanged = JSON.stringify(root.lutFiles) !== JSON.stringify(data.files)
                    if (filesChanged) {
                        root.lutFiles = data.files
                    }
                    if (labelsChanged) {
                        root.lutLabels = data.labels
                        lutCombo.model = data.labels
                    }
                    if (data.thumb_mtime !== undefined && root.previewVersion !== data.thumb_mtime) {
                        root.previewVersion = data.thumb_mtime
                    }
                    if (data.has_custom_thumbnail !== undefined) {
                        root.hasCustomThumbnail = !!data.has_custom_thumbnail
                    }
                    if (data.columns !== undefined && data.columns >= 1 && data.columns <= 4) {
                        if (root.gridColumns !== data.columns) {
                            root.gridColumns = data.columns
                        }
                    }
                    if (data.active_index >= 0 && data.active_index < data.labels.length) {
                        if (root.activeIndex !== data.active_index) {
                            root.activeIndex = data.active_index
                        }
                        if (!lutCombo.popup.visible && lutCombo.currentIndex !== data.active_index) {
                            lutCombo.currentIndex = data.active_index
                        }
                    }
                    if (data.intensity !== undefined && !intensitySlider.pressed && !intensityTimer.running) {
                        var srvInt = Math.round(data.intensity)
                        if (root.lutIntensity !== srvInt) {
                            root.lutIntensity = srvInt
                        }
                    }
                } catch(e) {}
            }
        }
        xhr.send()
    }

    function setGridColumns(cols) {
        var c = Math.max(1, Math.min(4, cols))
        root.gridColumns = c
        var xhr = new XMLHttpRequest()
        xhr.open("GET", "http://127.0.0.1:8999/columns?value=" + c, true)
        xhr.send()
    }

    function captureCurrentFrame() {
        if (root.isCapturingThumb) return
        root.isCapturingThumb = true
        var xhr = new XMLHttpRequest()
        xhr.open("GET", "http://127.0.0.1:8999/capture_thumbnail", true)
        xhr.onreadystatechange = function() {
            if (xhr.readyState === 4) {
                root.isCapturingThumb = false
                if (xhr.status === 200) {
                    try {
                        var data = JSON.parse(xhr.responseText)
                        if (data.thumb_mtime !== undefined) {
                            root.previewVersion = data.thumb_mtime
                        }
                        root.hasCustomThumbnail = !!data.has_custom_thumbnail
                    } catch(e) {}
                }
            }
        }
        xhr.send()
    }

    function resetThumbnail() {
        var xhr = new XMLHttpRequest()
        xhr.open("GET", "http://127.0.0.1:8999/capture_thumbnail?reset=1", true)
        xhr.onreadystatechange = function() {
            if (xhr.readyState === 4 && xhr.status === 200) {
                try {
                    var data = JSON.parse(xhr.responseText)
                    if (data.thumb_mtime !== undefined) {
                        root.previewVersion = data.thumb_mtime
                    }
                    root.hasCustomThumbnail = false
                } catch(e) {}
            }
        }
        xhr.send()
    }

    function stepLut(delta) {
        var count = root.lutLabels.length
        if (count <= 0) return
        var next = (root.activeIndex + delta + count) % count
        lutCombo.currentIndex = next
        root.applyLut(next)
    }

    Timer {
        id: reloadTimer
        interval: 80
        repeat: false
        property var targetVm: null
        onTriggered: {
            if (targetVm) {
                targetVm.modifyLutEnable(true)
            }
        }
    }

    function applyLut(index) {
        if (root.isSwitching) return
        root.isSwitching = true
        root.activeIndex = index
        autoRefreshTimer.restart()

        var xhr = new XMLHttpRequest()
        xhr.open("GET", "http://127.0.0.1:8999/switch?index=" + index + "&intensity=" + Math.round(root.lutIntensity), true)
        xhr.onreadystatechange = function() {
            if (xhr.readyState === 4) {
                root.isSwitching = false
                autoRefreshTimer.restart()
                var vm = root.getVm()
                if (vm) {
                    vm.modifyLutEnable(false)
                    reloadTimer.targetVm = vm
                    reloadTimer.restart()
                }
            }
        }
        xhr.send()
    }

    Timer {
        id: intensityTimer
        interval: 160
        repeat: false
        onTriggered: root.applyIntensity(root.lutIntensity)
    }

    function applyIntensity(value) {
        if (root.isSwitching) return
        var v = Math.max(0, Math.min(100, Math.round(value)))
        root.isSwitching = true
        root.lutIntensity = v
        autoRefreshTimer.restart()

        var xhr = new XMLHttpRequest()
        xhr.open("GET", "http://127.0.0.1:8999/intensity?value=" + v, true)
        xhr.onreadystatechange = function() {
            if (xhr.readyState === 4) {
                root.isSwitching = false
                autoRefreshTimer.restart()
                var vm = root.getVm()
                if (vm) {
                    vm.modifyLutEnable(false)
                    reloadTimer.targetVm = vm
                    reloadTimer.restart()
                }
            }
        }
        xhr.send()
    }

    // Auto-refresh timer to dynamically rescan directory
    Timer {
        id: autoRefreshTimer
        interval: 3500
        repeat: true
        running: true
        onTriggered: {
            root.refreshLutList()
        }
    }

    Component.onCompleted: {
        refreshLutList()
    }

    ColumnLayout {
        id: mainCol
        anchors.fill: parent
        spacing: 7

        // Toolbar: Use Frame button + Column count toggle (1 / 2 / 3 / 4)
        RowLayout {
            Layout.fillWidth: true
            spacing: 4

            Rectangle {
                id: useFrameBtn
                Layout.preferredHeight: 22
                implicitWidth: useFrameText.implicitWidth + 14
                radius: 4
                color: useFrameMouse.containsMouse ? "#3a3a3e" : "#242426"
                border.color: root.hasCustomThumbnail ? "#ffcc00" : "#3a3a3c"
                border.width: 1

                Text {
                    id: useFrameText
                    anchors.centerIn: parent
                    text: root.isCapturingThumb ? "Saving..." : "Use Frame"
                    color: root.hasCustomThumbnail ? "#ffcc00" : "#e5e5ea"
                    font.pixelSize: 10
                    font.bold: root.hasCustomThumbnail
                }

                MouseArea {
                    id: useFrameMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.captureCurrentFrame()
                }
            }

            Rectangle {
                visible: root.hasCustomThumbnail
                Layout.preferredWidth: 20
                Layout.preferredHeight: 22
                radius: 4
                color: resetThumbMouse.containsMouse ? "#3a3a3e" : "#242426"
                border.color: "#3a3a3c"
                border.width: 1

                Text {
                    anchors.centerIn: parent
                    text: "×"
                    color: "#aeaeb2"
                    font.pixelSize: 12
                }

                MouseArea {
                    id: resetThumbMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.resetThumbnail()
                }
            }

            Item { Layout.fillWidth: true }

            // Column layout selector: 1 / 2 / 3 / 4
            Row {
                spacing: 2
                Repeater {
                    model: [1, 2, 3, 4]
                    delegate: Rectangle {
                        width: 20
                        height: 22
                        radius: 4
                        color: root.gridColumns === modelData ? "#ffcc00" : (colMouse.containsMouse ? "#3a3a3e" : "#242426")
                        border.color: root.gridColumns === modelData ? "#ffcc00" : "#3a3a3c"
                        border.width: 1

                        Text {
                            anchors.centerIn: parent
                            text: String(modelData)
                            color: root.gridColumns === modelData ? "#111113" : "#d1d1d6"
                            font.pixelSize: 10
                            font.bold: root.gridColumns === modelData
                        }

                        MouseArea {
                            id: colMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.setGridColumns(modelData)
                        }
                    }
                }
            }
        }

        // Live full-name readout (shows hovered card, otherwise active LUT)
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 16
            spacing: 5

            Text {
                text: root.hoveredIndex >= 0 ? "Hover:" : "Active:"
                color: "#8e8e93"
                font.pixelSize: 10
            }

            Text {
                Layout.fillWidth: true
                text: {
                    var idx = root.hoveredIndex >= 0 ? root.hoveredIndex : root.activeIndex
                    if (idx >= 0 && idx < root.lutLabels.length) {
                        var raw = root.lutLabels[idx]
                        return root.cleanLutName(raw) + (root.isFilterLut(raw) ? "  (Filter)" : "")
                    }
                    return "—"
                }
                color: root.hoveredIndex >= 0 ? "#ffffff" : "#ffcc00"
                font.pixelSize: 10
                font.bold: true
                elide: Text.ElideRight
            }
        }

        // Scrollable Grid: 1, 2, 3, or 4 cards per row
        Flickable {
            id: gridFlickable
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(cardGrid.height, root.gridViewportHeight())
            contentWidth: width
            contentHeight: cardGrid.height
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            ScrollBar.vertical: ScrollBar {
                id: gridScrollBar
                policy: gridFlickable.contentHeight > gridFlickable.height ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded
                width: 4
            }

            Grid {
                id: cardGrid
                width: gridFlickable.width - (gridScrollBar.visible ? gridScrollBar.width + 4 : 0)
                columns: root.gridColumns
                rowSpacing: 8
                columnSpacing: 6

                Repeater {
                    model: root.lutLabels.length > 0 ? root.lutLabels : [
                        "Stock Rec.709", "Neutral No Look"
                    ]

                    delegate: Item {
                        id: cardRoot
                        width: Math.floor((cardGrid.width - ((root.gridColumns - 1) * cardGrid.columnSpacing)) / root.gridColumns)
                        height: root.cardThumbHeight() + 17

                        property string cardLabel: root.cleanLutName(modelData)
                        property bool isFilter: root.isFilterLut(modelData)

                        Column {
                            anchors.fill: parent
                            spacing: 3

                            Rectangle {
                                width: parent.width
                                height: root.cardThumbHeight()
                                radius: 6
                                clip: true
                                color: "#1c1c1e"

                                // Fallback gradient while the preview loads / if unavailable
                                Rectangle {
                                    anchors.fill: parent
                                    gradient: Gradient {
                                        GradientStop { position: 0.0; color: root.getGradientColors(index).c1 }
                                        GradientStop { position: 1.0; color: root.getGradientColors(index).c2 }
                                    }
                                }

                                // Live preview: the user's captured frame or Studio clip thumbnail with this LUT applied
                                Image {
                                    anchors.fill: parent
                                    source: "http://127.0.0.1:8999/preview?index=" + index + "&v=" + root.previewVersion
                                    asynchronous: true
                                    cache: true
                                    fillMode: Image.PreserveAspectCrop
                                    visible: status === Image.Ready
                                }

                                // Subtle F corner badge for Studio built-in filter LUTs
                                Rectangle {
                                    visible: cardRoot.isFilter
                                    anchors.left: parent.left
                                    anchors.top: parent.top
                                    anchors.margins: 3
                                    width: 12
                                    height: 12
                                    radius: 3
                                    color: "#bb000000"
                                    Text {
                                        anchors.centerIn: parent
                                        text: "F"
                                        color: "#ffcc00"
                                        font.pixelSize: 8
                                        font.bold: true
                                    }
                                }

                                // Hover brightness
                                Rectangle {
                                    anchors.fill: parent
                                    color: "#ffffff"
                                    opacity: cardMouseArea.containsMouse && root.activeIndex !== index ? 0.14 : 0.0
                                }

                                // Active Yellow Border
                                Rectangle {
                                    anchors.fill: parent
                                    color: "transparent"
                                    border.color: "#ffcc00"
                                    border.width: 2
                                    visible: root.activeIndex === index
                                }

                                MouseArea {
                                    id: cardMouseArea
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onEntered: root.hoveredIndex = index
                                    onExited: {
                                        if (root.hoveredIndex === index) root.hoveredIndex = -1
                                    }
                                    onClicked: {
                                        lutCombo.currentIndex = index
                                        root.applyLut(index)
                                    }
                                }

                                ToolTip.visible: cardMouseArea.containsMouse
                                ToolTip.delay: 250
                                ToolTip.text: cardRoot.cardLabel + (cardRoot.isFilter ? " (Filter)" : "")
                            }

                            Text {
                                text: cardRoot.cardLabel
                                color: root.activeIndex === index ? "#ffcc00" : (cardMouseArea.containsMouse ? "#ffffff" : "#b0b0b5")
                                font.pixelSize: root.gridColumns === 4 ? 9 : 10
                                elide: Text.ElideRight
                                width: parent.width
                                horizontalAlignment: Text.AlignHCenter
                            }
                        }
                    }
                }
            }
        }

        // Full Look Dropdown Selector + Up/Down Quick Navigation Arrows
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 28
            spacing: 6

            Text {
                Layout.preferredWidth: 32
                text: "Look"
                color: "#8e8e93"
                font.pixelSize: 12
                verticalAlignment: Text.AlignVCenter
            }

            ComboBox {
                id: lutCombo
                Layout.fillWidth: true
                Layout.preferredHeight: 28
                model: root.lutLabels.length > 0 ? root.lutLabels : ["Stock Rec.709"]

                background: Rectangle {
                    color: "#242426"
                    radius: 4
                    border.color: lutCombo.activeFocus ? "#ffcc00" : "#3a3a3c"
                    border.width: 1
                }

                contentItem: Text {
                    leftPadding: 8
                    rightPadding: 22
                    text: root.cleanLutName(lutCombo.displayText)
                    color: "#ffffff"
                    font.pixelSize: 11
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }

                popup: Popup {
                    y: lutCombo.height + 2
                    width: lutCombo.width
                    implicitHeight: Math.min(contentItem.implicitHeight, 240)
                    padding: 4
                    onAboutToShow: root.refreshLutList()

                    contentItem: ListView {
                        clip: true
                        implicitHeight: contentHeight
                        model: lutCombo.popup.visible ? lutCombo.delegateModel : null
                        currentIndex: lutCombo.highlightedIndex
                        ScrollIndicator.vertical: ScrollIndicator {}
                    }

                    background: Rectangle {
                        color: "#1c1c1e"
                        radius: 6
                        border.color: "#3a3a3c"
                        border.width: 1
                    }
                }

                delegate: ItemDelegate {
                    id: itemDlg
                    width: lutCombo.width - 8
                    height: 26
                    text: modelData || ""

                    contentItem: Text {
                        text: root.cleanLutName(itemDlg.text) + (root.isFilterLut(itemDlg.text) ? "  [F]" : "")
                        color: itemDlg.highlighted ? "#ffcc00" : "#e0e0e0"
                        font.pixelSize: 11
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight
                        leftPadding: 6
                    }

                    background: Rectangle {
                        color: itemDlg.highlighted ? "#2c2c2e" : "transparent"
                        radius: 4
                    }

                    highlighted: lutCombo.highlightedIndex === index
                }

                onActivated: function(index) {
                    root.applyLut(index)
                }
            }

            // Up / Down arrows to cycle through LUTs without opening the dropdown
            Column {
                spacing: 2
                Layout.preferredWidth: 22
                Layout.preferredHeight: 28

                Rectangle {
                    width: 22
                    height: 13
                    radius: 3
                    color: prevArrowMouse.containsMouse ? "#3a3a3e" : "#242426"
                    border.color: prevArrowMouse.containsMouse ? "#ffcc00" : "#3a3a3c"
                    border.width: 1

                    Text {
                        anchors.centerIn: parent
                        text: "▲"
                        color: prevArrowMouse.containsMouse ? "#ffcc00" : "#e5e5ea"
                        font.pixelSize: 7
                    }

                    MouseArea {
                        id: prevArrowMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.stepLut(-1)
                    }
                }

                Rectangle {
                    width: 22
                    height: 13
                    radius: 3
                    color: nextArrowMouse.containsMouse ? "#3a3a3e" : "#242426"
                    border.color: nextArrowMouse.containsMouse ? "#ffcc00" : "#3a3a3c"
                    border.width: 1

                    Text {
                        anchors.centerIn: parent
                        text: "▼"
                        color: nextArrowMouse.containsMouse ? "#ffcc00" : "#e5e5ea"
                        font.pixelSize: 7
                    }

                    MouseArea {
                        id: nextArrowMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.stepLut(1)
                    }
                }
            }
        }

        // Global LUT Intensity Slider (0-100%, default 100%)
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 24
            spacing: 8

            Text {
                Layout.preferredWidth: 46
                text: "Strength"
                color: "#8e8e93"
                font.pixelSize: 11
                verticalAlignment: Text.AlignVCenter
            }

            Slider {
                id: intensitySlider
                Layout.fillWidth: true
                from: 0
                to: 100
                stepSize: 1
                value: root.lutIntensity
                onMoved: {
                    root.lutIntensity = Math.round(value)
                    intensityTimer.restart()
                }
                onPressedChanged: {
                    if (!pressed) {
                        intensityTimer.stop()
                        root.applyIntensity(value)
                    }
                }
            }

            Text {
                Layout.preferredWidth: 34
                text: Math.round(intensitySlider.value) + "%"
                color: "#ffcc00"
                font.pixelSize: 11
                horizontalAlignment: Text.AlignRight
                verticalAlignment: Text.AlignVCenter
            }
        }
    }
}
