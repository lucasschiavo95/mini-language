const vscode = require("vscode");
const cp = require("child_process");
const path = require("path");

function activate(context) {
    const config = vscode.workspace.getConfiguration("mini");
    const launcher = config.get("launcherPath") || path.resolve(context.extensionPath, "..", "mini.py");
    const process = cp.spawn(config.get("pythonPath") || "python", [launcher, "lsp"], { stdio: "pipe" });
    const diagnostics = vscode.languages.createDiagnosticCollection("mini");
    const output = vscode.window.createOutputChannel("Mini");
    context.subscriptions.push(vscode.debug.registerDebugAdapterDescriptorFactory("mini", {
        createDebugAdapterDescriptor() {
            const settings = vscode.workspace.getConfiguration("mini");
            const executable = settings.get("launcherPath") || path.resolve(context.extensionPath, "..", "mini.py");
            return new vscode.DebugAdapterExecutable(settings.get("pythonPath") || "python", [executable, "debug-adapter"]);
        }
    }));
    context.subscriptions.push(vscode.debug.registerDebugConfigurationProvider("mini", {
        resolveDebugConfiguration(folder, config) {
            if (!config.type && !config.request && !config.name) {
                config.type = "mini";
                config.request = "launch";
                config.name = "Depurar Mini";
            }
            if (!config.program) config.program = vscode.window.activeTextEditor?.document.uri.fsPath;
            if (!config.program) return undefined;
            return config;
        }
    }));
    let buffer = Buffer.alloc(0), nextId = 1;
    const pending = new Map();

    function send(message) {
        const body = Buffer.from(JSON.stringify({ jsonrpc: "2.0", ...message }), "utf8");
        process.stdin.write(Buffer.concat([Buffer.from("Content-Length: " + body.length + "\r\n\r\n"), body]));
    }
    function request(method, params) {
        return new Promise((resolve, reject) => {
            const id = nextId++;
            const timer = setTimeout(() => { pending.delete(id); reject(new Error("Tempo de resposta excedido")); }, 10000);
            pending.set(id, { resolve: value => { clearTimeout(timer); resolve(value); },
                              reject: error => { clearTimeout(timer); reject(error); } });
            send({ id, method, params });
        });
    }
    function notify(method, params) { send({ method, params }); }
    function pos(p) { return new vscode.Position(p.line, p.character); }
    function range(r) { return new vscode.Range(pos(r.start), pos(r.end)); }
    process.stdout.on("data", chunk => {
        buffer = Buffer.concat([buffer, chunk]);
        while (true) {
            const marker = buffer.indexOf("\r\n\r\n");
            if (marker < 0) return;
            const match = /Content-Length:\s*(\d+)/i.exec(buffer.subarray(0, marker).toString());
            if (!match) { output.appendLine("Resposta inválida do servidor"); return; }
            const end = marker + 4 + Number(match[1]);
            if (buffer.length < end) return;
            const message = JSON.parse(buffer.subarray(marker + 4, end).toString("utf8"));
            buffer = buffer.subarray(end);
            if (message.id !== undefined && pending.has(message.id)) {
                const task = pending.get(message.id);
                pending.delete(message.id);
                message.error ? task.reject(new Error(message.error.message)) : task.resolve(message.result);
            } else if (message.method === "textDocument/publishDiagnostics") {
                const p = message.params;
                diagnostics.set(vscode.Uri.parse(p.uri), p.diagnostics.map(d =>
                    new vscode.Diagnostic(range(d.range), d.message, vscode.DiagnosticSeverity.Error)));
            }
        }
    });
    process.stderr.on("data", data => output.append(data.toString()));
    process.on("error", error => output.appendLine(error.message));
    process.on("exit", () => {
        for (const task of pending.values()) task.reject(new Error("Servidor encerrado"));
        pending.clear();
    });
    const doc = d => ({ uri: d.uri.toString() });
    const open = d => {
        if (d.languageId === "mini") notify("textDocument/didOpen", {
            textDocument: { ...doc(d), languageId: "mini", version: d.version, text: d.getText() }
        });
    };
    request("initialize", { processId: null, rootUri: null, capabilities: {} })
        .then(() => {
            notify("initialized", {});
            vscode.workspace.textDocuments.forEach(open);
            context.subscriptions.push(vscode.workspace.onDidOpenTextDocument(open));
            context.subscriptions.push(vscode.workspace.onDidChangeTextDocument(e => {
                if (e.document.languageId === "mini") notify("textDocument/didChange", {
                    textDocument: { ...doc(e.document), version: e.document.version },
                    contentChanges: e.contentChanges.map(c => ({
                        range: { start: { line: c.range.start.line, character: c.range.start.character },
                                 end: { line: c.range.end.line, character: c.range.end.character } },
                        text: c.text
                    }))
                });
            }));
            context.subscriptions.push(vscode.workspace.onDidCloseTextDocument(d => {
                if (d.languageId === "mini") notify("textDocument/didClose", { textDocument: doc(d) });
            }));
        }).catch(error => output.appendLine(error.message));
    const selector = { language: "mini" };
    const query = (method, d, p, extra = {}) => request(method, {
        textDocument: doc(d), ...(p ? { position: { line: p.line, character: p.character } } : {}), ...extra
    }).catch(error => { output.appendLine(error.message); return null; });
    context.subscriptions.push(vscode.languages.registerCompletionItemProvider(selector, {
        async provideCompletionItems(d, p) {
            return (await query("textDocument/completion", d, p) || [])
                .map(item => new vscode.CompletionItem(item.label));
        }
    }));
    context.subscriptions.push(vscode.languages.registerDefinitionProvider(selector, {
        async provideDefinition(d, p) {
            const result = await query("textDocument/definition", d, p);
            return result ? new vscode.Location(vscode.Uri.parse(result.uri), range(result.range)) : null;
        }
    }));
    context.subscriptions.push(vscode.languages.registerRenameProvider(selector, {
        async provideRenameEdits(d, p, newName) {
            const result = await query("textDocument/rename", d, p, { newName });
            if (!result) return null;
            const edit = new vscode.WorkspaceEdit();
            for (const [uri, edits] of Object.entries(result.changes))
                for (const e of edits) edit.replace(vscode.Uri.parse(uri), range(e.range), e.newText);
            return edit;
        }
    }));
    context.subscriptions.push(vscode.languages.registerDocumentFormattingEditProvider(selector, {
        async provideDocumentFormattingEdits(d) {
            const result = await query("textDocument/formatting", d);
            return (result || []).map(e => vscode.TextEdit.replace(range(e.range), e.newText));
        }
    }));
    context.subscriptions.push(diagnostics, output, { dispose: () => process.kill() });
}
exports.activate = activate;

