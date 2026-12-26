using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;

Console.OutputEncoding = Encoding.UTF8;
using var http = new HttpClient(new HttpClientHandler
{
    AllowAutoRedirect = false,
    UseProxy = false
})
{
    BaseAddress = new Uri("http://127.0.0.1:8040/v1/"),
    Timeout = TimeSpan.FromSeconds(40)
};
using var done = new CancellationTokenSource();
Console.CancelKeyPress += (_, e) => { e.Cancel = true; done.Cancel(); };

try
{
    var cli = new StationClient(http);
    if (args is ["--check"])
    {
        // Fetch a generated label and use its OCR result to scope a real search.
        byte[] plate = await http.GetByteArrayAsync("plates/1", done.Token);
        var label = await cli.ScanAsync(plate, done.Token);
        if (label.Station != "AOI-01") throw new InvalidDataException("Stationskennung fehlt.");
        var proof = await cli.LookupAsync(label.Station, "Die Beleuchtung ist ausgefallen.", done.Token);
        if (proof?.Code != "OPT-12") throw new InvalidDataException("Unerwartete Handbuchstelle.");
        Console.WriteLine($"OCR {label.Station} · {proof.Code} · Revision {proof.Revision}");
        return 0;
    }
    if (args is ["--scan", var file])
    {
        var info = new FileInfo(file);
        if (info.Length is < 1 or > 2_000_000) throw new InvalidDataException("Dateigröße prüfen.");
        var scan = await cli.ScanAsync(await File.ReadAllBytesAsync(file, done.Token), done.Token);
        Console.WriteLine($"{scan.Station ?? "Unbekannt"} · {scan.Reason}");
        return scan.Station is null ? 3 : 0;
    }
    if (args.Length != 2 || args[0] is not ("AOI-01" or "AOI-02") || args[1].Trim().Length is < 2 or > 240)
    {
        Console.Error.WriteLine("StationDesk AOI-01 \"Beschreibung\" | --scan schild.png | --check");
        return 2;
    }
    var article = await cli.LookupAsync(args[0], args[1], done.Token);
    if (article is null)
    {
        Console.WriteLine("Keine eindeutige Quelle. Bitte den Service kontaktieren.");
        return 3;
    }
    Console.WriteLine($"{article.Code} · {article.Title} · Revision {article.Revision}");
    Console.WriteLine(article.Response);
    return 0;
}
catch (OperationCanceledException)
{
    Console.Error.WriteLine("Vorgang abgebrochen oder Zeitlimit erreicht.");
    return 4;
}
catch (Exception error) when (error is IOException or HttpRequestException or JsonException or InvalidDataException or UnauthorizedAccessException)
{
    var reason = error is HttpRequestException { StatusCode: { } status } ? $"HTTP {(int)status}" : error.GetType().Name;
    Console.Error.WriteLine($"Anfrage fehlgeschlagen ({reason}). Lokale Demo und Eingabe prüfen.");
    return 1;
}

sealed record Scan(string? Station, string Reason);
sealed record Article(string Code, int Revision, string Title, string Response, string Station);
sealed record Hit(Article Source);
sealed record Results(bool? Eligible, List<Hit> Hits);

// Deliberately read-only. Only the dialogue can create a ticket after confirmation.
sealed class StationClient(HttpClient client)
{
    public async Task<Scan> ScanAsync(byte[] payload, CancellationToken token)
    {
        using var content = new ByteArrayContent(payload);
        content.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
        using var response = await client.PostAsync("ocr", content, token);
        response.EnsureSuccessStatusCode();
        return await response.Content.ReadFromJsonAsync<Scan>(token) ?? throw new InvalidDataException();
    }

    public async Task<Article?> LookupAsync(string station, string query, CancellationToken token)
    {
        // A bounded payload supplies the Content-Length required by the local API.
        var body = JsonSerializer.SerializeToUtf8Bytes(new { station, query, mode = "hybrid" });
        using var content = new ByteArrayContent(body);
        content.Headers.ContentType = new MediaTypeHeaderValue("application/json");
        using var response = await client.PostAsync("search", content, token);
        response.EnsureSuccessStatusCode();
        var result = await response.Content.ReadFromJsonAsync<Results>(token) ?? throw new InvalidDataException();
        var match = result.Hits.FirstOrDefault()?.Source;
        return result.Eligible is true && match?.Station == station ? match : null;
    }
}
