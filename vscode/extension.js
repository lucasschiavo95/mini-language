const vscode = require("vscode");
const path = require("path");
const { LanguageClient } = require("./client");

const SELECTOR = { language: "mini" };

function command(context, action) {
    const settings = vscode.workspace.getConfiguration("mini");
    const launcher = settings.get("launcherPath") || path.resolve(context.extensionPath, "..", "mini.py");
    return [settings.get("pythonPath") || "python", [launcher, action]];
}

const toPosition = p => new vscode.Position(p.line, p.character);
const toRange = r => new vscode.Range(toPosition(r.start), toPosition(r.end));
const fromPosition = p => ({ line: p.line, character: p.character });
const fromRange = r => ({ start: fromPosition(r.start), end: fromPosition(r.end) });
const identifier = document => ({ uri: document.uri.toString() });

function registerDebugger(context) {
    return [
        vscode.debug.registerDebugAdapterDescriptorFactory("mini", {
            createDebugAdapterDescriptor: () =>
                new vscode.DebugAdapterExecutable(...command(context, "debug-adapter"))
        }),
        vscode.debug.registerDebugConfigurationProvider("mini", {
            resolveDebugConfiguration(folder, config) {
                if (!config.type && !config.request && !config.name)
                    Object.assign(config, { type: "mini", request: "launch", name: "Depurar Mini" });
                if (!config.program) config.program = vscode.window.activeTextEditor?.document.uri.fsPath;
                return config.program ? config : undefined;
            }
        })
    ];
}

/** Keep the server's copy of each open document up to date. */
function synchronize(client) {
    const open = document => {
        if (document.languageId === "mini") client.notify("textDocument/didOpen", {
            textDocument: {
                ...identifier(document), languageId: "mini", version: document.version, text: document.getText()
            }
        });
    };
    vscode.workspace.textDocuments.forEach(open);
    return [
        vscode.workspace.onDidOpenTextDocument(open),
        vscode.workspace.onDidChangeTextDocument(({ document, contentChanges }) => {
            if (document.languageId === "mini") client.notify("textDocument/didChange", {
                textDocument: { ...identifier(document), version: document.version },
                contentChanges: contentChanges.map(change => ({ range: fromRange(change.range), text: change.text }))
            });
        }),
        vscode.workspace.onDidCloseTextDocument(document => {
            if (document.languageId === "mini")
                client.notify("textDocument/didClose", { textDocument: identifier(document) });
        })
    ];
}

function registerLanguageFeatures(client, log) {
    async function query(method, document, params) {
        try {
            return await client.request(`textDocument/${method}`, { textDocument: identifier(document), ...params });
        } catch (error) {
            log(error.message);
            return null;
        }
    }
    const languages = vscode.languages;
    return [
        languages.registerCompletionItemProvider(SELECTOR, {
            async provideCompletionItems(document, position) {
                const items = await query("completion", document, { position: fromPosition(position) });
                return (items || []).map(item => new vscode.CompletionItem(item.label));
            }
        }, "."),
        languages.registerDefinitionProvider(SELECTOR, {
            async provideDefinition(document, position) {
                const result = await query("definition", document, { position: fromPosition(position) });
                return result ? new vscode.Location(vscode.Uri.parse(result.uri), toRange(result.range)) : null;
            }
        }),
        languages.registerReferenceProvider(SELECTOR, {
            async provideReferences(document, position, { includeDeclaration }) {
                const places = await query("references", document,
                    { position: fromPosition(position), context: { includeDeclaration } });
                return (places || []).map(place => new vscode.Location(vscode.Uri.parse(place.uri), toRange(place.range)));
            }
        }),
        languages.registerRenameProvider(SELECTOR, {
            async provideRenameEdits(document, position, newName) {
                const result = await query("rename", document, { position: fromPosition(position), newName });
                if (!result) return null;
                const edit = new vscode.WorkspaceEdit();
                for (const [uri, edits] of Object.entries(result.changes))
                    for (const { range, newText } of edits)
                        edit.replace(vscode.Uri.parse(uri), toRange(range), newText);
                return edit;
            }
        }),
        languages.registerDocumentFormattingEditProvider(SELECTOR, {
            async provideDocumentFormattingEdits(document) {
                const edits = await query("formatting", document);
                return (edits || []).map(edit => vscode.TextEdit.replace(toRange(edit.range), edit.newText));
            }
        })
    ];
}

async function activate(context) {
    const output = vscode.window.createOutputChannel("Mini");
    const diagnostics = vscode.languages.createDiagnosticCollection("mini");
    const log = text => output.appendLine(text);
    const client = new LanguageClient(...command(context, "lsp"), {
        log,
        onNotification(method, params) {
            if (method !== "textDocument/publishDiagnostics") return;
            diagnostics.set(vscode.Uri.parse(params.uri), params.diagnostics.map(item =>
                new vscode.Diagnostic(toRange(item.range), item.message, item.severity === 2 ? vscode.DiagnosticSeverity.Warning : vscode.DiagnosticSeverity.Error)));
        }
    });
    context.subscriptions.push(diagnostics, output, client, ...registerDebugger(context),
        ...registerLanguageFeatures(client, log));
    try {
        await client.request("initialize", { processId: null, rootUri: null, capabilities: {} });
        client.notify("initialized", {});
        context.subscriptions.push(...synchronize(client));
    } catch (error) {
        log(error.message);
    }
}

exports.activate = activate;
