namespace RoleBand.EngineHost.Tests;

internal static class TestPorts
{
    /// <summary>A loopback port free at this moment that browsers open.</summary>
    public static int Free()
    {
        while (true)
        {
            var probe = new System.Net.Sockets.TcpListener(System.Net.IPAddress.Loopback, 0);
            probe.Start();
            var port = ((System.Net.IPEndPoint)probe.LocalEndpoint).Port;
            probe.Stop();
            if (BrowserPort.Usable(port)) return port;
        }
    }
}
