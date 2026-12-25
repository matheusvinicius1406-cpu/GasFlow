"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.DESKTOP_SESSION_FILENAME = void 0;
exports.desktopSessionPath = desktopSessionPath;
exports.readDesktopSession = readDesktopSession;
exports.writeDesktopSession = writeDesktopSession;
exports.clearDesktopSession = clearDesktopSession;
/**
 * Cofre da sessão do Desktop.
 *
 * O token de sessão do fluxo nativo NÃO fica no localStorage do renderer.
 * Vive em memória no main process e, quando o safeStorage (DPAPI/Keychain)
 * está disponível, é persistido cifrado em `desktop-session.bin` para a
 * restauração explícita (opt-in) no próximo boot.
 */
const path = __importStar(require("node:path"));
exports.DESKTOP_SESSION_FILENAME = "desktop-session.bin";
function desktopSessionPath(userData) {
    return path.join(userData, exports.DESKTOP_SESSION_FILENAME);
}
function readDesktopSession(userData, crypto, io) {
    if (!crypto.isAvailable())
        return null;
    const file = desktopSessionPath(userData);
    if (!io.exists(file))
        return null;
    const raw = io.readText(file);
    if (!raw)
        return null;
    try {
        const payload = JSON.parse(crypto.decrypt(raw));
        const token = typeof payload.token === "string" ? payload.token : "";
        const refreshToken = typeof payload.refreshToken === "string" ? payload.refreshToken : "";
        if (!token)
            return null;
        return { token, refreshToken };
    }
    catch {
        return null;
    }
}
function writeDesktopSession(userData, session, crypto, io) {
    if (!crypto.isAvailable())
        return false;
    if (!session.token)
        return false;
    try {
        const encoded = crypto.encrypt(JSON.stringify({ token: session.token, refreshToken: session.refreshToken || "" }));
        io.writeText(desktopSessionPath(userData), encoded);
        return true;
    }
    catch {
        return false;
    }
}
function clearDesktopSession(userData, io) {
    try {
        const file = desktopSessionPath(userData);
        if (io.exists(file))
            io.remove(file);
    }
    catch {
        /* best-effort */
    }
}
//# sourceMappingURL=desktop-session-store.js.map