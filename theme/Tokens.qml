import QtQuick
import Quickshell
import qs.services
pragma Singleton

Singleton {
    readonly property var installedFonts: Qt.fontFamilies()
    readonly property string font: resolveFont(Preferences.fontFamily)
    readonly property string clockFont: Preferences.clockFontFamily === "body" ? font : resolveFont(Preferences.clockFontFamily)
    readonly property var missingFonts: [...new Set([Preferences.fontFamily, Preferences.clockFontFamily]
        .filter(name => name !== "body" && name !== "Inter Variable" && !installedFonts.includes(name)))]

    function resolveFont(name: string): string {
        return name !== "Inter Variable" && installedFonts.includes(name) ? name : interFont.name;
    }

    function textSize(nominal: real): int {
        return Math.round(nominal + (Preferences.bodyFontSize - 9.75) * 4 / 3);
    }

    readonly property FontLoader
    interFont: FontLoader {
        source: Qt.resolvedUrl("../assets/fonts/InterVariable.ttf")
    }

    readonly property int textRenderType: Preferences.crispText ? Text.CurveRendering : Text.QtRendering
    readonly property int captionSize: textSize(11)
    readonly property int labelSize: textSize(13)
    readonly property int pillTextSize: textSize(14)
    readonly property int pillTextWeight: Font.Medium

    readonly property int readingSize:14
    readonly property real readingLeading:1.42
    readonly property int spacingUnit: Preferences.spacingUnit
    readonly property int surfaceRadius: Preferences.surfaceRadius
    readonly property int fieldRadius: Preferences.fieldRadius
    readonly property real titleTracking:-.25
    readonly property real borderAlpha:.08
    readonly property string iconFont: "Material Symbols Rounded"
    readonly property bool reducedMotion: Quickshell.env("MODESTY_REDUCED_MOTION") === "1" || Preferences.motion === "instant"
    readonly property bool modernLockMotion: !reducedMotion && Preferences.lockScreenStyle === "modern"
    readonly property int lockTransitionDuration: duration(modernLockMotion ? Preferences.modernLockDuration : Preferences.lockDuration)
    readonly property int lockReturnLead: modernLockMotion ? Math.round(50 / Preferences.motionSpeed) : 0
    readonly property int lockReboundDuration: modernLockMotion && Preferences.lockRebound ? Math.round(90 / Preferences.motionSpeed) : 0
    readonly property int lockDesktopFade: modernLockMotion ? Math.round(90 / Preferences.motionSpeed) : 0
    readonly property int lockDepartureDuration: lockReturnLead + lockTransitionDuration + lockReboundDuration + lockDesktopFade
    readonly property bool gentle: Preferences.motion === "gentle"
    // Width leads depth on expansion. Reverse the order on collapse.
    readonly property real panelSpringFrequency: gentle ? 4.25 : 4.65
    readonly property real panelDepthFrequency: gentle ? 3.8 : 4.1
    readonly property real panelSpringDamping: gentle ? .75 : .68
    function smoothStep(progress: real): real {
        const t = Math.max(0, Math.min(1, progress));
        return t * t * (3 - 2 * t);
    }
    function panelExtent(value: real, minimum: real, maximum: real, elastic: bool): real {
        if (value >= minimum) return Math.min(maximum, value);
        const travel = Math.min(6, minimum * .07);
        const compression = minimum - value;
        return Math.min(maximum, elastic ? minimum - travel * compression / (travel + compression) : minimum);
    }
    function duration(ms: real): int { return reducedMotion ? 0 : Math.round(ms / Preferences.motionSpeed); }
    readonly property int animFast: duration(140)
    readonly property int animMedium: duration(240)
    readonly property int animSlow: duration(380)
    readonly property int morphDuration: duration(gentle ? 330 : 285)
    readonly property int collapseDuration: duration(gentle ? 275 : 230)
}
