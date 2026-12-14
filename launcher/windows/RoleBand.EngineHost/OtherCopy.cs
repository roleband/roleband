using System.Text.Json;

namespace RoleBand.EngineHost;

/// <summary>The other channel's copy of RoleBand, which a release or Store build names in its <c>build.json</c>: the
/// GitHub copy for the Store's, the Store's for a GitHub release once its Partner Center identity is known. Windows treats
/// the two as different apps, each with its own history, so Settings says when both are installed.</summary>
/// <param name="Channel"><c>release</c> for the GitHub copy, <c>store</c> for the Microsoft Store's.</param>
public sealed record OtherCopy(string Channel, string PackageName, string Publisher)
{
    /// <summary>The other copy a build's marker names, or null when it names none or is not a release or Store build. A
    /// marker that names its own channel, or names one without its package or publisher, names none.</summary>
    public static OtherCopy? Of(string resources)
    {
        try
        {
            using var record = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(resources, "build.json")));
            var root = record.RootElement;
            if (root.ValueKind != JsonValueKind.Object || !root.TryGetProperty("channel", out var own)
                || !root.TryGetProperty("other_copy", out var other) || other.ValueKind != JsonValueKind.Object)
                return null;
            static string? Text(JsonElement value, string name) =>
                value.TryGetProperty(name, out var field) && field.ValueKind == JsonValueKind.String
                && !string.IsNullOrWhiteSpace(field.GetString()) ? field.GetString() : null;
            return (own.ValueKind == JsonValueKind.String ? own.GetString() : null, Text(other, "channel")) is
                       ("release", "store") or ("store", "release")
                   && Text(other, "package_name") is { } name && Text(other, "publisher") is { } publisher
                ? new OtherCopy(Text(other, "channel")!, name, publisher) : null;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or JsonException) { return null; }
    }

    /// <summary>What Settings says while Windows has the other copy installed for this account, else null.</summary>
    /// <param name="installed">Whether Windows has a package of this name and publisher installed for this account.</param>
    public static string? Notice(NativeCopy copy, OtherCopy? other, Func<string, string, bool> installed) =>
        other is not null && installed(other.PackageName, other.Publisher)
            ? copy[other.Channel == "store" ? "windows-other-copy-store" : "windows-other-copy-github"] : null;

    /// <summary>Asks Windows, for the account this runs as, which needs no administrator.</summary>
    public static bool InstalledForUser(string packageName, string publisher) =>
        new Windows.Management.Deployment.PackageManager().FindPackagesForUser(string.Empty, packageName, publisher).Any();
}
