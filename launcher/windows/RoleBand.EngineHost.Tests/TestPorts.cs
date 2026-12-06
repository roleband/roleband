using System.Net;
using System.Net.Sockets;

namespace RoleBand.EngineHost.Tests;

internal static class TestPorts
{
    /// <summary>A loopback port free at this moment that browsers open, on both loopbacks where the system has two.</summary>
    public static int Free()
    {
        while (true)
        {
            var probe = new TcpListener(IPAddress.Loopback, 0);
            probe.Start();
            try
            {
                var port = ((IPEndPoint)probe.LocalEndpoint).Port;
                if (BrowserPort.Usable(port) && FreeOnIPv6(port)) return port;
            }
            finally { probe.Stop(); }
        }
    }

    // The engine binds a port on both loopbacks, so a port held on ::1 alone is busy to it.
    private static bool FreeOnIPv6(int port)
    {
        try
        {
            using var probe = new Socket(AddressFamily.InterNetworkV6, SocketType.Stream, ProtocolType.Tcp) { ExclusiveAddressUse = true };
            probe.Bind(new IPEndPoint(IPAddress.IPv6Loopback, port));
            return true;
        }
        catch (SocketException error) when (error.SocketErrorCode is SocketError.AddressNotAvailable or SocketError.AddressFamilyNotSupported)
        {
            return true;
        }
        catch (SocketException)
        {
            return false;
        }
    }
}
