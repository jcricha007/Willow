using System.Text.Json;
using Valinor.Desktop;
using Valinor.Projects;

internal static class Program
{
    const string App = "willow", Format = "willow-workspace/1", Release = "0.1.0";
    const int Limit = 193 << 20;
    static bool IsWillow(Document d) => d.Owner == App && d.Format == Format;

    static async Task<string> Invoke(string operation, Stream? input = null)
    {
        using var child = LocalInterpreter.Start(AppContext.BaseDirectory, Environment.CurrentDirectory, operation, true);
        using var timeout = new CancellationTokenSource(TimeSpan.FromMinutes(2));
        try
        {
            child.BeginErrorReadLine();
            var response = child.StandardOutput.ReadToEndAsync(timeout.Token);
            if (input != null) await input.CopyToAsync(child.StandardInput.BaseStream, timeout.Token);
            child.StandardInput.Close();
            await child.WaitForExitAsync(timeout.Token);
            if (child.ExitCode != 0) throw new InvalidDataException($"WILLOW rejected {operation}.");
            return (await response).Trim();
        }
        finally
        {
            if (!child.HasExited) child.Kill(entireProcessTree: true);
        }
    }

    static void Describe(Snapshot snapshot)
    {
        var p = snapshot.Project;
        Console.WriteLine(JsonSerializer.Serialize(new {
            p.Id, p.Name, p.Generation, token = ChunkStore.Digest(snapshot.Encode()),
            documents = p.Documents.Select(d => new {
                d.Id, d.Name, d.Owner, d.Format, d.Sequence, d.Data.Bytes, d.Data.Digest, willow = IsWillow(d)
            }),
            history = p.History.Select(r => new { r.Id, r.Name, documents = r.Documents.Where(IsWillow)
                .Select(d => new { d.Id, d.Name, d.Sequence, d.Data.Digest }) })
        }, JsonSerializerOptions.Web));
    }

    static void Require(string path, string ext)
    {
        if (!String.Equals(Path.GetExtension(path), ext, StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException($"Choose a {ext} path.");
    }

    static async Task Export(ChunkStore store, string source, string id, string target, string? revision)
    {
        Require(source, ".valinor");
        Require(target, ".willow");
        var p = Portable.Open(source, store).Project;
        var docs = revision == null ? p.Documents : p.History.Single(r => r.Id == Guid.Parse(revision)).Documents;
        var doc = docs.Single(d => d.Id == Guid.Parse(id) && IsWillow(d));
        if (doc.Data.Bytes is <= 0 or > Limit) throw new InvalidDataException("Invalid workspace size.");
        using var data = new MemoryStream((int)doc.Data.Bytes);
        store.CopyTo(doc.Data, data);
        data.Position = 0;
        var verified = await Invoke("--validate", data);
        if (verified != doc.Data.Digest.ToLowerInvariant()) throw new InvalidDataException("Workspace changed.");
        using var file = new FileStream(target, FileMode.CreateNew, FileAccess.Write);
        data.WriteTo(file);
    }

    static async Task Save(ChunkStore store, string input, string target, string? source = null,
                           string? token = null, string? id = null)
    {
        Require(input, ".willow");
        Require(target, ".valinor");
        using var guard = source == null ? null : File.OpenRead(source);
        ProjectState project;
        if (source != null)
        {
            Require(source, ".valinor");
            var original = Portable.Open(source, store);
            if (ChunkStore.Digest(original.Encode()) != token)
                throw new InvalidDataException("Project changed. List the documents again.");
            project = original.Project;
        }
        else project = ProjectState.New(Guid.NewGuid(), Path.GetFileNameWithoutExtension(target));

        using var data = File.OpenRead(input);
        if (data.Length is <= 0 or > Limit) throw new InvalidDataException("Invalid workspace size.");
        string validated = await Invoke("--validate", data);
        data.Position = 0;
        var stored = store.Put(data);
        if (validated != stored.Digest.ToLowerInvariant()) throw new InvalidDataException("Workspace changed.");
        var docs = project.Documents.ToList();
        if (id == null)
            docs.Add(new(Guid.NewGuid(), Path.GetFileName(input), App, Format, Release, 1, stored));
        else
        {
            int i = docs.FindIndex(d => d.Id == Guid.Parse(id) && IsWillow(d));
            if (i < 0) throw new InvalidDataException("Select a current WILLOW document.");
            var prior = docs[i];
            if (prior.Data.Digest == stored.Digest) throw new InvalidDataException("No change to record.");
            var checkpoint = new Revision(Guid.NewGuid(), project.Parent, "Before WILLOW edit",
                DateTimeOffset.UtcNow, project.Documents);
            project = project with { Parent = checkpoint.Id, History = [.. project.History, checkpoint] };
            docs[i] = prior with { Data = stored, Sequence = checked(prior.Sequence + 1), Producer = Release };
        }
        var next = Snapshot.Pin(project with { Documents = docs.ToArray(), Generation = checked(project.Generation + 1) });
        Portable.NoSidecars(target);
        string temp = Path.Combine(Path.GetDirectoryName(Path.GetFullPath(target))!, Guid.NewGuid() + ".tmp");
        try
        {
            Portable.WriteNew(temp, next, store);
            File.Move(temp, target, overwrite: false);
        }
        finally { File.Delete(temp); }
        Describe(next);
    }

    public static async Task<int> Main(string[] args)
    {
        try
        {
            if (args is ["--standalone"])
            {
                using var editor = LocalInterpreter.Start(AppContext.BaseDirectory, Environment.CurrentDirectory,
                    "--standalone", false);
                await editor.WaitForExitAsync();
                return editor.ExitCode;
            }
            if (args is ["--probe"])
            {
                string reply = await Invoke("--probe");
                if (reply != $"{App} {Release}") return 1;
                Console.WriteLine(reply);
                return 0;
            }
            var scratch = Directory.CreateTempSubdirectory("willow-");
            try
            {
                var store = new ChunkStore(scratch.FullName);
                switch (args)
                {
                    case ["list", var path]: Require(path, ".valinor"); Describe(Portable.Open(path)); break;
                    case ["create", var input, var output]: await Save(store, input, output); break;
                    case ["add", var path, var token, var input, var output]:
                        await Save(store, input, output, path, token); break;
                    case ["revise", var path, var token, var id, var input, var output]:
                        await Save(store, input, output, path, token, id); break;
                    case ["extract", var path, var id, var output]:
                        await Export(store, path, id, output, null); break;
                    case ["extract", var path, var id, var output, var rev]:
                        await Export(store, path, id, output, rev); break;
                    default: throw new ArgumentException("Expected --probe, --standalone, list, create, add, revise or extract.");
                }
            }
            finally { scratch.Delete(recursive: true); }
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine("WILLOW: " + ex.Message);
            return 2;
        }
    }
}
