import QtQuick
import QtQuick.Layouts
import qs.services
import qs.components
import qs.theme

ColumnLayout {
    id:root
    spacing:10
    function reveal(key){
        if(key==="private-typing"&&typingToggle.enabled)return typingToggle;
        return privacyToggle.enabled?privacyToggle:captureStatus;
    }
    Component.onCompleted:LumaCapture.refresh()
    RowLayout {
        Layout.fillWidth:true;spacing:12
        PanelText {Layout.fillWidth:true;text:"Hide Luma from screen sharing";font.pixelSize:Tokens.textSize(13);font.weight:Font.Medium;wrapMode:Text.WordWrap}
        Toggle {
            id:privacyToggle;objectName:"custom-private-capture"
            implicitWidth:40;implicitHeight:32
            text:"Hide Luma from screen sharing"
            Accessible.description:captureStatus.text
            checked:LumaCapture.state?.enabled===true
            enabled:LumaCapture.canToggle
            onToggled:{LumaCapture.setEnabled(checked);checked=Qt.binding(()=>LumaCapture.state?.enabled===true);}
        }
    }
    PanelText {
        id:captureStatus;objectName:"custom-private-capture-status"
        Layout.fillWidth:true;wrapMode:Text.WordWrap
        activeFocusOnTab:!privacyToggle.enabled
        Accessible.name:text
        text:LumaCapture.status
        font.pixelSize:Tokens.textSize(12);color:Theme.subtext
    }
    PanelText {
        objectName:"custom-private-capture-error"
        Layout.fillWidth:true;wrapMode:Text.WordWrap
        visible:!!LumaCapture.error;text:LumaCapture.error
        font.pixelSize:Tokens.textSize(12);color:Theme.red
    }
    ActionButton {
        objectName:"custom-private-capture-refresh"
        text:"Refresh";implicitHeight:28
        enabled:LumaCapture.available&&!LumaCapture.busy
        Accessible.description:"Check the saved setting and active screen sharing protection."
        onClicked:LumaCapture.refresh()
    }
    RowLayout {
        Layout.fillWidth:true;spacing:12
        PanelText {Layout.fillWidth:true;text:"Private typing";font.pixelSize:Tokens.textSize(13);font.weight:Font.Medium}
        Toggle {
            id:typingToggle;objectName:"custom-private-typing"
            implicitWidth:40;implicitHeight:32
            text:"Private typing"
            Accessible.description:typingHelp.text
            checked:Preferences.lumaPrivateTyping
            enabled:LumaCapture.available&&!LumaCapture.busy
            onToggled:{Preferences.set("lumaPrivateTyping",checked);checked=Qt.binding(()=>Preferences.lumaPrivateTyping);}
        }
    }
    PanelText {
        id:typingHelp
        Layout.fillWidth:true;wrapMode:Text.WordWrap
        text:"With Screen Hide on, private typing keeps focus in the previous app while you type in Luma. Analyze Page requires private typing."
        font.pixelSize:Tokens.textSize(12);color:Theme.subtext
    }
    PanelText {
        Layout.fillWidth:true;wrapMode:Text.WordWrap
        text:"Screen Hide also hides the island, dock, clock, and shared cursor in supported captures. Stop sharing before changing Screen Hide. Other capture methods can still show Luma."
        font.pixelSize:Tokens.textSize(12);color:Theme.subtext
    }
}
