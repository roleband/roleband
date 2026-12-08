namespace RoleBand.EngineHost;

/// <summary>The flags the notification-area icon is added and changed with. Its text reaches the shell as the
/// icon's name, never with the flag that shows the standard tooltip: under version-4 notifications the shell then
/// draws no tooltip, so a scan's changing state never leaves a box over the desktop.</summary>
public static class TrayShell
{
    public const uint Message = 0x1, Icon = 0x2, Tip = 0x4;

    /// <summary>Adding the icon, or adding it again after Explorer restarted, sends every part.</summary>
    public const uint Place = Message | Icon | Tip;

    /// <summary>The parts that changed since the last update; nothing changed sends nothing.</summary>
    public static uint Change(bool icon, bool text) => (icon ? Icon : 0u) | (text ? Tip : 0u);
}
