const cp = require("child_process");

const REQUEST_TIMEOUT = 10000;
const SEPARATOR = "\r\n\r\n";

/** Talks to the Mini language server over its standard input and output. */
class LanguageClient {
    constructor(command, args, { log, onNotification }) {
        this.log = log;
        this.onNotification = onNotification;
        this.buffer = Buffer.alloc(0);
        this.nextId = 1;
        this.pending = new Map();
        this.running = true;
        this.server = cp.spawn(command, args, { stdio: "pipe" });
        this.server.stdout.on("data", chunk => this.receive(chunk));
        this.server.stderr.on("data", data => log(data.toString().trimEnd()));
        this.server.stdin.on("error", error => log(error.message));
        this.server.on("error", error => this.stop(error.message));
        this.server.on("exit", () => this.stop("Servidor encerrado"));
    }

    stop(reason) {
        if (!this.running) return;
        this.running = false;
        this.log(reason);
        for (const id of [...this.pending.keys()]) this.settle(id, { error: { message: reason } });
    }

    dispose() {
        this.stop("Servidor encerrado");
        this.server.kill();
    }

    send(message) {
        const body = Buffer.from(JSON.stringify({ jsonrpc: "2.0", ...message }), "utf8");
        this.server.stdin.write(Buffer.concat([Buffer.from(`Content-Length: ${body.length}${SEPARATOR}`), body]));
    }

    notify(method, params) {
        if (this.running) this.send({ method, params });
    }

    request(method, params) {
        if (!this.running) return Promise.reject(new Error("Servidor encerrado"));
        return new Promise((resolve, reject) => {
            const id = this.nextId++;
            const timer = setTimeout(
                () => this.settle(id, { error: { message: "Tempo de resposta excedido" } }), REQUEST_TIMEOUT);
            this.pending.set(id, { resolve, reject, timer });
            this.send({ id, method, params });
        });
    }

    settle(id, message) {
        const task = this.pending.get(id);
        if (!task) return;
        this.pending.delete(id);
        clearTimeout(task.timer);
        if (message.error) task.reject(new Error(message.error.message));
        else task.resolve(message.result);
    }

    receive(chunk) {
        this.buffer = Buffer.concat([this.buffer, chunk]);
        while (true) {
            const marker = this.buffer.indexOf(SEPARATOR);
            if (marker < 0) return;
            const start = marker + SEPARATOR.length;
            const match = /Content-Length:\s*(\d+)/i.exec(this.buffer.subarray(0, marker).toString());
            if (!match) {
                // Skip the invalid header, or no later message would be read.
                this.log("Resposta inválida do servidor");
                this.buffer = this.buffer.subarray(start);
                continue;
            }
            const end = start + Number(match[1]);
            if (this.buffer.length < end) return;
            const body = this.buffer.subarray(start, end).toString("utf8");
            this.buffer = this.buffer.subarray(end);
            try {
                this.dispatch(JSON.parse(body));
            } catch (error) {
                this.log(error.message);
            }
        }
    }

    dispatch(message) {
        if (message.method) this.onNotification(message.method, message.params);
        else this.settle(message.id, message);
    }
}

module.exports = { LanguageClient };
