// @ts-nocheck
"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.extractJsonBlock = extractJsonBlock;
exports.parseMoney = parseMoney;
exports.coerceOrder = coerceOrder;
exports.parseOrdersJson = parseOrdersJson;
const MAX_HTML_CHARS = 120_000; // mantido por compatibilidade de contrato
function errResult(message, source) {
    return { orders: [], errors: [{ message }], model: "", source };
}
/** Remove fences ```json e devolve o primeiro objeto/array JSON balanceado. */
function extractJsonBlock(raw) {
    let text = raw.trim();
    const fence = text.match(/```(?:json)?\s*([\s\S]*?)```/i);
    if (fence)
        text = fence[1].trim();
    const start = text.search(/[[{]/);
    if (start === -1)
        return null;
    const open = text[start];
    const close = open === "{" ? "}" : "]";
    let depth = 0;
    let inString = false;
    let escaped = false;
    for (let i = start; i < text.length; i++) {
        const ch = text[i];
        if (inString) {
            if (escaped)
                escaped = false;
            else if (ch === "\\")
                escaped = true;
            else if (ch === '"')
                inString = false;
            continue;
        }
        if (ch === '"')
            inString = true;
        else if (ch === open)
            depth++;
        else if (ch === close) {
            depth--;
            if (depth === 0)
                return text.slice(start, i + 1);
        }
    }
    return null;
}
/** parseMoney pt-BR — mesmo comportamento do normalizer do agente. */
function parseMoney(value) {
    if (typeof value === "number")
        return Number.isFinite(value) ? value : null;
    if (value === null || value === undefined)
        return null;
    let text = String(value).trim();
    if (!text)
        return null;
    text = text.replace(/[^\d,.]/g, "");
    if (!text)
        return null;
    if (text.includes(",") && text.includes(".")) {
        if (text.lastIndexOf(",") > text.lastIndexOf("."))
            text = text.replace(/\./g, "").replace(",", ".");
        else
            text = text.replace(/,/g, "");
    }
    else if (text.includes(",")) {
        text = text.replace(",", ".");
    }
    const n = Number.parseFloat(text);
    return Number.isFinite(n) ? n : null;
}
function toInt(value, fallback) {
    const n = typeof value === "number" ? value : Number.parseInt(String(value ?? ""), 10);
    return Number.isFinite(n) && n > 0 ? Math.floor(n) : fallback;
}
function strOrNull(value) {
    if (value === null || value === undefined)
        return "";
    const s = String(value).trim();
    return s.toLowerCase() === "null" ? "" : s;
}
/** Aceita aliases comuns que os modelos costumam devolver. */
function pick(obj, keys) {
    for (const k of keys) {
        if (obj[k] !== undefined && obj[k] !== null)
            return obj[k];
    }
    return undefined;
}
function hash(s) {
    let h = 0;
    for (let i = 0; i < s.length; i++)
        h = (Math.imul(31, h) + s.charCodeAt(i)) | 0;
    return h;
}
/** Coerção de um pedido "solto" do modelo → NormalizedOrder (ou erro controlado). */
function coerceOrder(raw, index) {
    if (typeof raw !== "object" || raw === null) {
        return { error: { message: `pedido #${index}: formato inesperado (${typeof raw})` } };
    }
    const obj = raw;
    const itemsRaw = pick(obj, ["items", "itens", "products", "produtos"]);
    const items = [];
    if (Array.isArray(itemsRaw)) {
        itemsRaw.forEach((it, i) => {
            if (typeof it !== "object" || it === null)
                return;
            const o = it;
            const name = strOrNull(pick(o, ["product_name", "nome", "produto", "name", "item"]));
            if (!name)
                return;
            items.push({
                product_name: name,
                quantity: toInt(pick(o, ["quantity", "quantidade", "qtd", "qty"]), 1),
                unit_price: parseMoney(pick(o, ["unit_price", "preco_unitario", "price", "valor_unitario"])),
            });
        });
    }
    if (items.length === 0) {
        // modelo às vezes coloca produto direto no pedido
        const single = strOrNull(pick(obj, ["product", "produto", "item"]));
        if (single)
            items.push({ product_name: single, quantity: toInt(pick(obj, ["quantity", "quantidade", "qtd"]), 1) });
    }
    if (items.length === 0) {
        return { error: { message: `pedido #${index}: sem itens reconhecíveis` } };
    }
    const externalId = strOrNull(pick(obj, ["external_id", "id", "pedido", "numero", "order_id"]));
    const clientName = strOrNull(pick(obj, ["client_name", "cliente", "nome", "client"]));
    if (!externalId && !clientName) {
        return { error: { message: `pedido #${index}: sem external_id nem client_name` } };
    }
    const total = parseMoney(pick(obj, ["total", "valor", "valor_total", "amount"]));
    const fingerprint = `${externalId}|${clientName}|${items.map((i) => `${i.quantity}x${i.product_name}`).join(",")}`;
    return {
        order: {
            external_id: externalId || `ai-${Math.abs(hash(fingerprint))}`,
            client_name: clientName,
            client_phone: strOrNull(pick(obj, ["client_phone", "telefone", "phone", "whatsapp"])),
            client_email: strOrNull(pick(obj, ["client_email", "email"])).includes("@")
                ? strOrNull(pick(obj, ["client_email", "email"]))
                : "",
            address: strOrNull(pick(obj, ["address", "endereco", "entrega"])),
            items,
            total,
            delivery_fee: parseMoney(pick(obj, ["delivery_fee", "frete", "entrega_taxa"])),
            payment_method: strOrNull(pick(obj, ["payment_method", "pagamento", "forma_pagamento"])) || null,
            status: strOrNull(pick(obj, ["status", "situacao"])),
            notes: "extraído via IA no GasFlow Desktop",
        },
    };
}
/** Parse defensivo da resposta do modelo → pedidos + erros. */
function parseOrdersJson(raw) {
    const orders = [];
    const errors = [];
    const block = extractJsonBlock(raw);
    if (!block) {
        return { orders, errors: [{ message: `modelo não devolveu JSON reconhecível: "${raw.slice(0, 200)}"` }] };
    }
    let parsed;
    try {
        parsed = JSON.parse(block);
    }
    catch (e) {
        return { orders, errors: [{ message: `JSON inválido do modelo: ${e.message}` }] };
    }
    const list = Array.isArray(parsed)
        ? parsed
        : typeof parsed === "object" && parsed !== null && Array.isArray(parsed.orders)
            ? parsed.orders
            : null;
    if (!list) {
        return { orders, errors: [{ message: 'JSON do modelo não contém "orders" (array)' }] };
    }
    list.forEach((entry, i) => {
        const res = coerceOrder(entry, i);
        if (res.order)
            orders.push(res.order);
        else if (res.error)
            errors.push(res.error);
    });
    return { orders, errors };
}
