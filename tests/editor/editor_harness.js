// Runs the VS Code extension against the real language server with a simulated editor.
const assert = require("assert");
const Module = require("module");
const path = require("path");

const [python, root] = process.argv.slice(2);
const settings = { pythonPath: python, launcherPath: path.join(root, "mini.py") };
const providers = {}, listeners = {}, diagnostics = new Map(), log = [];
const disposable = { dispose() {} };
const provider = kind => (selector, implementation) => { providers[kind] = implementation; return disposable; };
const listener = kind => callback => { listeners[kind] = callback; return disposable; };

class Position { constructor(line, character) { Object.assign(this, { line, character }); } }
class Range { constructor(start, end) { Object.assign(this, { start, end }); } }
const vscode = {
    Position, Range,
    Location: class { constructor(uri, range) { Object.assign(this, { uri, range }); } },
    CompletionItem: class { constructor(label) { this.label = label; } },
    Diagnostic: class { constructor(range, message) { Object.assign(this, { range, message }); } },
    DiagnosticSeverity: { Error: 0 },
    DebugAdapterExecutable: class { constructor(program, args) { Object.assign(this, { program, args }); } },
    WorkspaceEdit: class { constructor() { this.edits = []; } replace(...edit) { this.edits.push(edit); } },
    TextEdit: { replace: (range, newText) => ({ range, newText }) },
    Uri: { parse: text => ({ toString: () => text }) },
    window: { createOutputChannel: () => ({ appendLine: text => log.push(text), ...disposable }) },
    debug: {
        registerDebugAdapterDescriptorFactory: (type, factory) => { providers.adapter = factory; return disposable; },
        registerDebugConfigurationProvider: (type, factory) => { providers.configuration = factory; return disposable; }
    },
    languages: {
        createDiagnosticCollection: () => ({ set: (uri, items) => diagnostics.set(uri.toString(), items), ...disposable }),
        registerCompletionItemProvider: provider("completion"),
        registerDefinitionProvider: provider("definition"),
        registerReferenceProvider: provider("references"),
        registerRenameProvider: provider("rename"),
        registerDocumentFormattingEditProvider: provider("formatting")
    },
    workspace: {
        textDocuments: [],
        getConfiguration: () => ({ get: name => settings[name] }),
        onDidOpenTextDocument: listener("open"),
        onDidChangeTextDocument: listener("change"),
        onDidCloseTextDocument: listener("close")
    }
};
const load = Module._load;
Module._load = (name, ...rest) => name === "vscode" ? vscode : load(name, ...rest);
const { activate } = require(path.join(root, "vscode", "extension.js"));
const { LanguageClient } = require(path.join(root, "vscode", "client.js"));

async function until(condition) {
    for (let i = 0; i < 1000 && !condition(); i++) await new Promise(resolve => setTimeout(resolve, 10));
    assert(condition(), `Tempo esgotado: ${condition}`);
}

async function features() {
    const uri = "file:///projeto/main.mini";
    const document = {
        languageId: "mini", version: 1, uri: vscode.Uri.parse(uri),
        getText: () => "let valor: int = 1\nif true {\nprint(valor)\n}\n"
    };
    vscode.workspace.textDocuments = [document];
    const context = { extensionPath: path.join(root, "vscode"), subscriptions: [] };
    await activate(context);
    await until(() => diagnostics.has(uri));
    assert.deepStrictEqual(diagnostics.get(uri), []);
    const use = new Position(2, 7);
    const labels = (await providers.completion.provideCompletionItems(document, use)).map(item => item.label);
    assert(labels.includes("valor"));
    const definition = await providers.definition.provideDefinition(document, use);
    assert.deepStrictEqual({ ...definition.range.start }, { line: 0, character: 4 });
    const count = async includeDeclaration =>
        (await providers.references.provideReferences(document, use, { includeDeclaration })).length;
    assert.deepStrictEqual([await count(true), await count(false)], [2, 1]);
    assert.strictEqual((await providers.rename.provideRenameEdits(document, use, "total")).edits.length, 2);
    const [edit] = await providers.formatting.provideDocumentFormattingEdits(document);
    assert(edit.newText.includes("\n    print(valor)\n"));
    listeners.change({
        document: { ...document, version: 2 },
        contentChanges: [{ range: new Range(new Position(0, 17), new Position(0, 18)), text: '"a"' }]
    });
    await until(() => diagnostics.get(uri).length === 1);
    assert.deepStrictEqual(providers.adapter.createDebugAdapterDescriptor().args,
        [settings.launcherPath, "debug-adapter"]);
    context.subscriptions.forEach(item => item.dispose());
}

async function failures() {
    settings.pythonPath = path.join(root, "programa-inexistente");
    await activate({ extensionPath: path.join(root, "vscode"), subscriptions: [] });
    assert(log.some(text => text.includes("ENOENT")), log.join("\n"));

    const received = [];
    const client = new LanguageClient(process.execPath, ["-e", "process.stdin.resume()"],
        { log: text => log.push(text), onNotification: method => received.push(method) });
    const frame = body => Buffer.from(`Content-Length: ${Buffer.byteLength(body)}\r\n\r\n${body}`);
    client.receive(Buffer.from("lixo\r\n\r\n"));
    client.receive(frame("{"));
    const last = frame('{"method":"ação"}');
    client.receive(last.subarray(0, 30));
    client.receive(last.subarray(30));
    assert.deepStrictEqual(received, ["ação"]);
    const waiting = client.request("x", {});
    client.dispose();
    await assert.rejects(waiting, /encerrado/);
    await assert.rejects(client.request("y", {}), /encerrado/);
}

features().then(failures).then(() => console.log("OK"), error => { console.error(error, log); process.exit(1); });
