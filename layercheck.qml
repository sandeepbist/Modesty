//@ pragma Env QT_QPA_PLATFORMTHEME=generic
//@ pragma Env MODESTY_PREVIEW=1
import QtQuick
import Quickshell
import "modules/island" as Island
import "modules/canvas" as Canvas
import "modules/accounts" as Accounts
import qs.services
ShellRoot {
    Island.Island { id:island;visible: false }
    Island.IslandDropTarget { sourceIsland:island;visible: false }
    Canvas.CommandCanvas { visible: false }
    Accounts.AccountsPanel { controller: AiAccounts; visible: false }
    Timer { interval: 150; running: true; onTriggered: { console.log("VALIDATION COMPLETE"); Qt.quit(); } }
}
