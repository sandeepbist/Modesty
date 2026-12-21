import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import qs.services
import qs.theme
import qs.components

FocusScope {
    id: root
    readonly property bool preview: SystemInfo.preview
    readonly property var prompt: Authorization.prompt
    readonly property var flow: prompt ? null : Authorization.flow
    readonly property var request: Authorization.requestInfo
    readonly property bool keyring: !!prompt && !prompt.admin
    readonly property bool confirmOnly: prompt?.confirm ?? false
    readonly property bool creating: !confirmOnly && !!prompt?.["password-new"]
    readonly property bool waiting: prompt ? Authorization.submitted : !!flow && !flow.isCompleted && !flow.isResponseRequired
    readonly property string notice: prompt?.warning || flow?.supplementaryMessage || ""
    readonly property bool mismatch: creating && !!repeatField.text && response.text !== repeatField.text
    readonly property bool hasError: !!prompt?.warning || !!flow?.supplementaryIsError
    readonly property bool canSubmit: !preview && !waiting && (confirmOnly ||
        (response.enabled && response.text.length > 0 && (!creating || response.text === repeatField.text)))
    readonly property var application: {
        if (prompt) return null;
        const program = request.program ?? "", policy = (request.policy ?? "").toLowerCase();
        return DesktopEntries.applications.values.find(entry => {
            if (program) {
                const name = program.split("/").pop();
                if (/^(?:env|sh|bash|zsh|python[\d.]*|flatpak)$/.test(name)) return false;
                return (entry.command?.[0] ?? "").split("/").pop() === name;
            }
            return policy && entry.id.toLowerCase().replace(/\.desktop$/, "") === policy;
        }) ?? null;
    }
    readonly property string applicationName: keyring ? "GNOME Keyring" : prompt?.admin ? "sudo"
        : application?.name || request.name || "System authorization"
    readonly property string applicationIcon: application?.icon || flow?.iconName || request.icon || ""
    readonly property string iconPath: !prompt && applicationIcon && !/^dialog-|^security-/.test(applicationIcon)
        ? Quickshell.iconPath(applicationIcon, true) : ""
    readonly property string caption: prompt ? (confirmOnly && prompt.description && prompt.message && prompt.message !== prompt.description
        ? prompt.message + "\n" + prompt.description : prompt.description || prompt.message || prompt.title || "")
        : request.caption || flow?.message || (preview ? "Approve a change to system settings." : "")
    readonly property string details: prompt ? (keyring ? [!confirmOnly && prompt.message !== caption ? prompt.message : "",
        "GNOME Keyring did not identify the original app."].filter(Boolean).join("\n") : "Only approve a sudo command you started.")
        : [flow?.message !== caption ? flow?.message : "", request.program, flow?.actionId].filter(Boolean).join("\n")
    property bool detailsExpanded: false
    property real shake: 0
    implicitHeight: form.implicitHeight + 28
    function measure(): void { IslandState.measurePanel("authentication", implicitHeight); }
    function focusResponse(): void {
        if (confirmOnly) cancelButton.forceActiveFocus();
        else if (response.enabled) response.forceActiveFocus();
    }
    function clearInput(): void { response.clear(); repeatField.clear(); }
    function reset(): void {
        clearInput();
        detailsExpanded = false;
        choice.checked = prompt?.["choice-chosen"] ?? false;
        if (hasError && !Tokens.reducedMotion) errorMotion.restart();
        Qt.callLater(focusResponse);
    }
    function submit(): void {
        if (!canSubmit) return;
        Authorization.submit(confirmOnly ? "" : response.text, choice.checked);
        clearInput();
    }
    function dismiss(): void {
        clearInput();
        if (!preview) Authorization.cancel();
        if (IslandState.menu === "authentication") IslandState.closeMenu();
    }
    onImplicitHeightChanged: Qt.callLater(measure)
    onActiveFocusChanged: if (activeFocus) Qt.callLater(focusResponse)
    Keys.onEscapePressed: dismiss()
    Component.onCompleted: { reset(); Qt.callLater(measure); }
    Component.onDestruction: clearInput()
    Connections {
        target: Authorization
        function onFlowChanged() { if (!root.prompt) root.reset(); }
        function onPromptChanged() { root.clearInput(); Qt.callLater(root.reset); }
    }
    Connections {
        target: root.flow
        function onAuthenticationFailed() { root.reset(); }
        function onSelectedIdentityChanged() { root.reset(); }
    }

    component SecretField: EntryField {
        id: field
        required property string hint
        Layout.fillWidth: true
        implicitHeight: 44
        leftPadding: 14; rightPadding: 14
        maximumLength: 1024
        font.pixelSize: Tokens.textSize(15)
        horizontalAlignment: TextInput.AlignHCenter
        echoMode: TextInput.Password
        inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
        passwordMaskDelay: 0
        passwordCharacter: "●"
        color: echoMode === TextInput.Normal ? Theme.text : "transparent"
        selectedTextColor: color
        caretRevealed: echoMode === TextInput.Normal && text.length > 0
        onEnabledChanged: if (!enabled) clear()
        Accessible.name: hint
        PasswordDots {
            anchors.centerIn: parent
            maximumWidth: parent.width - 40
            length: Array.from(field.text).length
            visible: field.echoMode === TextInput.Password
        }
        PanelText {
            anchors.fill: parent; anchors.margins: 6
            visible: !field.text.length && !field.preeditText.length
            text: field.hint
            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
            color: Theme.subtext; font.pixelSize: Tokens.textSize(13)
        }
        background: Rectangle {
            color: Theme.withAlpha(Theme.text, field.activeFocus ? .065 : .035)
            border.color: field.activeFocus ? Theme.withAlpha(Theme.accent,.55) : Theme.withAlpha(Theme.text,.08)
            radius: Tokens.fieldRadius
            Behavior on color { ColorAnimation { duration: Tokens.animFast } }
            Behavior on border.color { ColorAnimation { duration: Tokens.animFast } }
            SurfaceLighting { anchors.fill: parent; radius: parent.radius; focused: field.activeFocus; working: root.waiting }
        }
    }

    ColumnLayout {
        id: form
        x: 14; y: 14; width: Math.max(0,parent.width-28); spacing: 11
        Item {
            Layout.fillWidth: true; Layout.preferredHeight: 45
            Image {
                id: brand
                anchors.centerIn: parent; width: 40; height: 40
                source: root.iconPath; sourceSize: Qt.size(80,80)
                fillMode: Image.PreserveAspectFit; mipmap: true; visible: status === Image.Ready
            }
            AuthorizationEmblem { anchors.centerIn: parent; visible: !root.keyring && !brand.visible }
            Rectangle {
                anchors.centerIn: parent; width: 44; height: 44; radius: 22; visible: root.keyring
                color: Theme.withAlpha(Theme.accent,.08)
                border.color: Theme.withAlpha(Theme.accent,.22)
                Icon { anchors.centerIn: parent; icon: "key"; size: 23; color: Theme.accent }
            }
            IconButton {
                anchors.right: parent.right; anchors.top: parent.top
                size: 16; icon: root.detailsExpanded ? "expand_less" : "info"
                label: root.detailsExpanded ? "Hide request details" : "Request details"
                color: root.detailsExpanded ? Theme.accent : Theme.subtext
                visible: !!root.details
                onClicked: root.detailsExpanded = !root.detailsExpanded
            }
        }
        ColumnLayout {
            Layout.fillWidth: true; spacing: 4
            PanelText {
                Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter
                text: root.keyring ? (root.prompt.title || (root.creating ? "New keyring" : "Saved passwords")) : "Administrator access"
                color: Theme.accent; font.pixelSize: Tokens.textSize(11); font.weight: Font.Medium
            }
            PanelText {
                Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter
                text: root.applicationName
                font.pixelSize: Tokens.textSize(19); font.weight: Font.DemiBold; font.letterSpacing: -.3
            }
        }
        Flickable {
            Layout.fillWidth: true; Layout.preferredHeight: Math.min(108, message.implicitHeight)
            visible: !!root.caption
            contentHeight: message.implicitHeight; clip: true; boundsBehavior: Flickable.StopAtBounds
            onContentHeightChanged: contentY = 0
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            PanelText {
                id: message
                width: parent.width-12; x: 6
                text: root.caption + (root.detailsExpanded ? "\n\n" + root.details : "")
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap; elide: Text.ElideNone
                font.pixelSize: Tokens.textSize(13); lineHeight: 1.22; color: Theme.subtext
            }
        }
        ComboBox {
            id: identity
            Layout.fillWidth: true; Layout.preferredHeight: 36
            visible: (root.flow?.identities?.length ?? 0) > 1
            model: root.flow?.identities ?? []; textRole: "displayName"
            currentIndex: model.indexOf(root.flow?.selectedIdentity)
            onActivated: index => { if (root.flow) root.flow.selectedIdentity = model[index]; }
            Accessible.name: "Authorize as"; font.family: Tokens.font; font.pixelSize: Tokens.textSize(12)
            background: Rectangle { radius: 10; color: Theme.surfaceSolid; border.color: identity.activeFocus ? Theme.accent : Theme.withAlpha(Theme.text,.12) }
            contentItem: PanelText { leftPadding: 12; rightPadding: 28; text: identity.displayText; verticalAlignment: Text.AlignVCenter; font.pixelSize: Tokens.textSize(12) }
        }
        SecretField {
            id: response
            objectName: "authResponse"
            visible: !root.confirmOnly
            enabled: visible && !root.waiting && (root.preview || !!root.prompt || !!root.flow?.isResponseRequired)
            hint: root.creating ? "New keyring password"
                : root.keyring ? "Keyring password" : root.flow?.inputPrompt || "Password"
            echoMode: root.flow?.responseVisible ? TextInput.Normal : TextInput.Password
            transform: Translate { x: root.shake }
            onEnabledChanged: if (enabled) Qt.callLater(root.focusResponse)
            onAccepted: root.creating ? repeatField.forceActiveFocus() : root.submit()
        }
        SecretField {
            id: repeatField
            objectName: "authRepeat"
            visible: root.creating
            enabled: visible && response.enabled
            hint: "Confirm new password"
            onAccepted: root.submit()
        }
        PanelText {
            Layout.fillWidth: true; visible: !!text
            horizontalAlignment: Text.AlignHCenter
            text: root.mismatch && (!repeatField.activeFocus || repeatField.length >= response.length) ? "Passwords don’t match" : root.notice
            font.pixelSize: Tokens.textSize(12)
            color: root.hasError || root.mismatch ? Theme.red : Theme.subtext
            wrapMode: Text.Wrap; maximumLineCount: 4; elide: Text.ElideRight
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 10
            visible: !!root.prompt?.["choice-label"]
            PanelText { Layout.fillWidth: true; text: choice.text; font.pixelSize: Tokens.textSize(12); wrapMode: Text.Wrap; elide: Text.ElideNone }
            Toggle { id: choice; text: root.prompt?.["choice-label"] || ""; enabled: !root.waiting }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 10
            ActionButton {
                id: cancelButton
                Layout.fillWidth: true; Layout.preferredWidth: 1; implicitHeight: 38
                text: root.prompt?.["cancel-label"] || "Cancel"
                onClicked: root.dismiss()
            }
            ActionButton {
                Layout.fillWidth: true; Layout.preferredWidth: 1; implicitHeight: 38
                text: root.waiting ? "Verifying…" : root.prompt?.["continue-label"] || "Allow"
                primary: true; enabled: root.canSubmit
                opacity: enabled ? 1 : .67
                Behavior on opacity { NumberAnimation { duration: Tokens.animFast } }
                onClicked: root.submit()
            }
        }
    }
    SequentialAnimation {
        id: errorMotion
        NumberAnimation { target: root; property: "shake"; to: -3; duration: Tokens.duration(55) }
        NumberAnimation { target: root; property: "shake"; to: 3; duration: Tokens.duration(85) }
        NumberAnimation { target: root; property: "shake"; to: 0; duration: Tokens.duration(95); easing.type: Easing.OutCubic }
    }
}
