import * as net from "net";
import * as os from "os";
import * as path from "path";
import * as vscode from "vscode";

interface EditorFilePayload {
  path: string;
  line: number;
  column: number;
  is_dirty: boolean;
}

interface IpcResponse {
  ok: boolean;
  payload?: Record<string, unknown>;
  error?: string;
}

function resolveSocketPath(): string {
  const configured = vscode.workspace
    .getConfiguration("wcg")
    .get<string>("socketPath", "")
    .trim();
  if (configured) {
    return configured;
  }
  const envSock = process.env.WCG_SOCKET_PATH?.trim();
  if (envSock) {
    return envSock;
  }
  const runtimeDir = process.env.XDG_RUNTIME_DIR?.trim();
  if (runtimeDir) {
    return path.join(runtimeDir, "wcg", "wcg.sock");
  }
  const uid = typeof process.getuid === "function" ? String(process.getuid()) : "user";
  return path.join(os.tmpdir(), `wcg-${uid}`, "wcg.sock");
}

function sendIpcRequest(
  socketPath: string,
  action: string,
  payload: Record<string, unknown>
): Promise<IpcResponse> {
  return new Promise((resolve, reject) => {
    const client = net.createConnection(socketPath);
    client.setTimeout(1500);

    const body = Buffer.from(JSON.stringify({ action, payload }), "utf-8");
    const header = Buffer.allocUnsafe(4);
    header.writeUInt32BE(body.length, 0);

    let chunks: Buffer[] = [];
    let totalLen = 0;

    client.on("connect", () => {
      client.write(Buffer.concat([header, body]));
    });

    client.on("data", (chunk: Buffer) => {
      chunks.push(chunk);
      totalLen += chunk.length;
      if (totalLen >= 4) {
        const joined = Buffer.concat(chunks);
        const expected = joined.readUInt32BE(0);
        if (joined.length >= 4 + expected) {
          client.end();
          try {
            const parsed = JSON.parse(joined.subarray(4, 4 + expected).toString("utf-8"));
            resolve(parsed as IpcResponse);
          } catch (err) {
            reject(err);
          }
        }
      }
    });

    client.on("timeout", () => {
      client.destroy();
      reject(new Error("wcg IPC timeout"));
    });
    client.on("error", (err) => reject(err));
  });
}

function collectEditorState(): Record<string, unknown> {
  const folders = (vscode.workspace.workspaceFolders ?? []).map((f) => f.uri.fsPath);
  const openFiles: EditorFilePayload[] = [];
  const seen = new Set<string>();

  for (const editor of vscode.window.visibleTextEditors) {
    if (editor.document.uri.scheme !== "file") {
      continue;
    }
    const fsPath = editor.document.uri.fsPath;
    seen.add(fsPath);
    openFiles.push({
      path: fsPath,
      line: editor.selection.active.line + 1,
      column: editor.selection.active.character + 1,
      is_dirty: editor.document.isDirty,
    });
  }

  for (const doc of vscode.workspace.textDocuments) {
    if (doc.uri.scheme !== "file" || seen.has(doc.uri.fsPath)) {
      continue;
    }
    openFiles.push({
      path: doc.uri.fsPath,
      line: 1,
      column: 1,
      is_dirty: doc.isDirty,
    });
  }

  const active = vscode.window.activeTextEditor;
  const activeFile =
    active && active.document.uri.scheme === "file" ? active.document.uri.fsPath : null;

  return {
    editors: [
      {
        editor: "vscode",
        workspace_folders: folders,
        open_files: openFiles,
        active_file: activeFile,
      },
    ],
  };
}

async function applyPendingRestore(socketPath: string): Promise<void> {
  try {
    const resp = await sendIpcRequest(socketPath, "editor.poll_restore", {});
    if (!resp.ok || !resp.payload) {
      return;
    }
    const openFiles = resp.payload.open_files;
    if (!Array.isArray(openFiles)) {
      return;
    }
    for (const item of openFiles) {
      if (typeof item !== "object" || item === null) {
        continue;
      }
      const record = item as Record<string, unknown>;
      if (typeof record.path !== "string") {
        continue;
      }
      const uri = vscode.Uri.file(record.path);
      const doc = await vscode.workspace.openTextDocument(uri);
      const line = Math.max(0, Number(record.line ?? 1) - 1);
      const col = Math.max(0, Number(record.column ?? 1) - 1);
      const pos = new vscode.Position(line, col);
      await vscode.window.showTextDocument(doc, {
        preview: false,
        selection: new vscode.Range(pos, pos),
      });
    }
  } catch {
    // Ignore when daemon is not running.
  }
}

export function activate(context: vscode.ExtensionContext): void {
  const pushNow = async (): Promise<void> => {
    try {
      await sendIpcRequest(resolveSocketPath(), "editor.push_state", collectEditorState());
    } catch {
      // Daemon may not be running; fail silently.
    }
  };

  context.subscriptions.push(
    vscode.commands.registerCommand("wcg.syncEditorState", pushNow),
    vscode.window.onDidChangeActiveTextEditor(() => void pushNow()),
    vscode.window.onDidChangeTextEditorSelection(() => void pushNow()),
    vscode.workspace.onDidOpenTextDocument(() => void pushNow()),
    vscode.workspace.onDidSaveTextDocument(() => void pushNow())
  );

  const pollTimer = setInterval(() => {
    void applyPendingRestore(resolveSocketPath());
  }, 1500);
  context.subscriptions.push({ dispose: () => clearInterval(pollTimer) });

  void pushNow();
}

export function deactivate(): void {
  // No cleanup beyond disposables required.
}
