#!/usr/bin/env node
// Resolve every HTTP call in a downloaded web bundle into METHOD + concrete path template, with file:line:col.
// usage: node resolve-routes.mjs SITE(wp|ma) BUNDLE_DIR > routes.jsonl   (needs `npm i acorn` next to it or in NODE_PATH)
// Placeholders: {name} = function parameter / runtime value; {?expr} = could not be resolved statically (kept visible, never guessed).
// shortcut: constant propagation only (const/var inits, helper functions, class fields, esbuild imports, webpack config.get keys); no loops/flow.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const acorn = require("acorn");

const [site, dir] = process.argv.slice(2);
const METHODS = new Set(["get", "post", "put", "patch", "delete", "head", "options", "request"]);
const BASE = site === "wp" ? "https://api.wallapop.com/" : "";

// ---- MA config (API_*_URL / *_VERSION_* literals present in main bundle) ----
const CFG = {};
if (site === "ma") {
  for (const f of fs.readdirSync(dir).filter((x) => x.endsWith(".js"))) {
    const t = fs.readFileSync(path.join(dir, f), "utf8");
    for (const m of t.matchAll(/\b((?:API_|)[A-Z0-9_]+(?:URL|VERSION[_A-Z0-9]*|AUTOCOMPLETE|GEOCODER|V6)):"([^"]*)"/g)) {
      (CFG[m[1]] ||= new Set()).add(m[2]);
    }
  }
}
const cfgVal = (k) => {
  const s = CFG[k]; if (!s) return null;
  const a = [...s].filter((v) => !/\.net|pre-|internal|localhost|local\.|http:\/\/ms-|global-pre/.test(v));
  return a.length ? a[0] : [...s][0];
};

// ---- parse ----
const files = {};
for (const f of fs.readdirSync(dir).filter((x) => x.endsWith(".js")).sort()) {
  const src = fs.readFileSync(path.join(dir, f), "utf8");
  let ast;
  for (const sourceType of ["module", "script"]) {
    try { ast = acorn.parse(src, { ecmaVersion: "latest", sourceType, locations: true, allowHashBang: true, allowReturnOutsideFunction: true }); break; } catch (e) { /* try next */ }
  }
  if (!ast) { console.error("parse fail", f); continue; }
  files[f] = { name: f, ast, decl: new Map(), imports: new Map(), exports: new Map(), members: new Map(), classes: new Map() };
}

const isFn = (n) => /^(Function(Declaration|Expression)|ArrowFunctionExpression)$/.test(n.type);
const isScope = (n) => isFn(n) || n.type === "Program" || n.type === "BlockStatement" || n.type === "ClassBody" || n.type === "StaticBlock";

function link(F) {
  // parent pointers + scope-level declarations
  const stack = [];
  (function walk(n, parent) {
    if (!n || typeof n.type !== "string") return;
    n.parent = parent;
    n.file = F;
    const sc = () => { let p = parent; while (p && !isScope(p)) p = p.parent; return p; };
    const reg = (name, entry, scopeNode) => {
      const s = scopeNode || sc();
      if (!s) return;
      s.decls ||= new Map();
      if (!s.decls.has(name)) s.decls.set(name, entry);
    };
    if (n.type === "VariableDeclarator" && n.id.type === "Identifier" && n.init) reg(n.id.name, { kind: "init", node: n.init });
    else if (n.type === "VariableDeclarator" && n.id.type === "ObjectPattern" && n.init) {
      for (const p of n.id.properties) if (p.type === "Property" && p.value.type === "Identifier" && !p.computed)
        reg(p.value.name, { kind: "destruct", obj: n.init, key: p.key.name || p.key.value });
    }
    // minified code assigns without declaring in the same function: `case 0: return o=A+B,p=...` -> treat the first assignment as the value
    if (n.type === "AssignmentExpression" && n.operator === "=" && n.left.type === "Identifier") reg(n.left.name, { kind: "init", node: n.right });
    if (n.type === "FunctionDeclaration" && n.id) reg(n.id.name, { kind: "fn", node: n });
    if (n.type === "FunctionExpression" && n.id) reg(n.id.name, { kind: "fn", node: n }, n);
    if (n.type === "ClassDeclaration" && n.id) reg(n.id.name, { kind: "class", node: n });
    if (n.type === "ClassExpression" && n.id) reg(n.id.name, { kind: "class", node: n }, n);
    if (isFn(n)) n.params.forEach((p, i) => {
      if (p.type === "Identifier") reg(p.name, { kind: "param", fn: n, i }, n);
      else if (p.type === "AssignmentPattern" && p.left.type === "Identifier") reg(p.left.name, { kind: "param", fn: n, i, dflt: p.right }, n);
      else if (p.type === "ObjectPattern") for (const q of p.properties) if (q.type === "Property" && q.value.type === "Identifier")
        reg(q.value.name, { kind: "paramkey", fn: n, i, key: q.key.name || q.key.value }, n);
    });
    if (n.type === "ImportDeclaration") for (const s of n.specifiers)
      F.imports.set(s.local.name, { from: path.basename(n.source.value), name: s.type === "ImportSpecifier" ? (s.imported.name ?? s.imported.value) : s.type === "ImportDefaultSpecifier" ? "default" : "*" });
    if (n.type === "ExportNamedDeclaration" && !n.source) for (const s of n.specifiers) F.exports.set(s.exported.name ?? s.exported.value, s.local.name);
    if (n.type === "ExportDefaultDeclaration" && n.declaration.type === "Identifier") F.exports.set("default", n.declaration.name);
    // Foo.BAR = "x" / this.X = expr (enum members, class fields lowered by the compiler)
    if (n.type === "AssignmentExpression" && n.operator === "=" && n.left.type === "MemberExpression" && !n.left.computed) {
      const key = n.left.property.name;
      if (n.left.object.type === "Identifier") (F.members.get(n.left.object.name) || F.members.set(n.left.object.name, new Map()).get(n.left.object.name)).set(key, n.right);
      else if (n.left.object.type === "ThisExpression") {
        let c = parent; while (c && c.type !== "ClassBody") c = c.parent;
        if (c) (c.thisMembers ||= new Map()).set(key, n.right);
      }
    }
    for (const k in n) {
      if (k === "parent" || k === "file" || k === "decls" || k === "thisMembers") continue;
      const v = n[k];
      if (Array.isArray(v)) v.forEach((c) => c && typeof c.type === "string" && walk(c, n));
      else if (v && typeof v.type === "string") walk(v, n);
    }
  })(F.ast, null);
}
Object.values(files).forEach(link);

// ---- evaluator: returns array of strings (alternatives) ----
const MAXALT = 12;
const cart = (A, B) => { const o = []; for (const a of A) for (const b of B) { o.push(a + b); if (o.length >= MAXALT) return o; } return o; };
const lookup = (name, from) => {
  for (let p = from; p; p = p.parent) if (p.decls && p.decls.has(name)) return { scope: p, d: p.decls.get(name) };
  return null;
};
function exportedDecl(file, expName, depth) {
  const F = files[file]; if (!F || depth > 6) return null;
  const local = F.exports.get(expName); if (local == null) return null;
  const r = lookup(local, F.ast);
  if (r) return r;
  const imp = F.imports.get(local);
  return imp ? exportedDecl(imp.from, imp.name, depth + 1) : null;
}
const ph = (s) => ["{?" + s + "}"];
const src = (n) => n.file ? "" : "";
function ev(n, env, depth = 0) {
  if (!n) return ph("empty");
  if (depth > 14) return ph("depth");
  switch (n.type) {
    case "Literal": return [String(n.value)];
    case "TemplateLiteral": {
      let acc = [n.quasis[0].value.cooked];
      n.expressions.forEach((e, i) => { acc = cart(cart(acc, ev(e, env, depth + 1)), [n.quasis[i + 1].value.cooked]); });
      return acc;
    }
    case "BinaryExpression": if (n.operator === "+") return cart(ev(n.left, env, depth + 1), ev(n.right, env, depth + 1)); return ph("bin" + n.operator);
    case "LogicalExpression": return [...ev(n.left, env, depth + 1), ...ev(n.right, env, depth + 1)].slice(0, MAXALT);
    case "ConditionalExpression": return [...ev(n.consequent, env, depth + 1), ...ev(n.alternate, env, depth + 1)].slice(0, MAXALT);
    case "ParenthesizedExpression": return ev(n.expression, env, depth + 1);
    case "SequenceExpression": return ev(n.expressions[n.expressions.length - 1], env, depth + 1);
    case "AwaitExpression": return ev(n.argument, env, depth + 1);
    case "Identifier": return evIdent(n, env, depth);
    case "ThisExpression": return ph("this");
    case "MemberExpression": return evMember(n, env, depth);
    case "CallExpression": return evCall(n, env, depth);
    case "ObjectExpression": return ph("object");
    case "UnaryExpression": return n.operator === "+" || n.operator === "!" ? ev(n.argument, env, depth + 1) : ph("unary");
    default: return ph(n.type);
  }
}
function evDecl(r, name, env, depth) {
  const d = r.d;
  if (d.kind === "init") return ev(d.node, env, depth + 1);
  if (d.kind === "param" || d.kind === "paramkey") {
    const th = env?.get(d.fn)?.[d.i];
    if (th) {
      if (d.kind === "param") return ev(th.node, th.env, depth + 1);
      if (th.node.type === "ObjectExpression") {
        const p = th.node.properties.find((q) => q.type === "Property" && (q.key.name || q.key.value) === d.key);
        if (p) return ev(p.value, th.env, depth + 1);
      }
    }
    return ["{" + name + "}"];
  }
  if (d.kind === "destruct") {
    if (d.obj.type === "ObjectExpression") {
      const p = d.obj.properties.find((q) => q.type === "Property" && (q.key.name || q.key.value) === d.key);
      if (p) return ev(p.value, env, depth + 1);
    }
    return ["{" + name + "}"];
  }
  return ph(name + ":" + d.kind);
}
function evIdent(n, env, depth) {
  const r = lookup(n.name, n);
  if (r) return evDecl(r, n.name, env, depth);
  const F = n.file; const imp = F.imports.get(n.name);
  if (imp) {
    const x = exportedDecl(imp.from, imp.name, 0);
    if (x) return evDecl(x, n.name, null, depth);
    return ph("import:" + n.name);
  }
  if (n.name === "undefined") return [""];
  return ["{" + n.name + "}"];
}
function objProp(objNode, key, env, depth) {
  if (objNode.type === "ObjectExpression") {
    const p = objNode.properties.find((q) => q.type === "Property" && (q.key.name || q.key.value) === key);
    if (p) return ev(p.value, env, depth + 1);
  }
  return null;
}
function evMember(n, env, depth) {
  const key = n.computed ? (n.property.type === "Literal" ? String(n.property.value) : null) : n.property.name;
  if (key === "baseUrl") return [BASE];
  if (key == null) return ph("computed");
  if (n.object.type === "ThisExpression") {
    let c = n; while (c && c.type !== "ClassBody") c = c.parent;
    if (c) {
      const f = c.body.find((m) => m.type === "PropertyDefinition" && !m.computed && m.key.name === key && m.value);
      if (f) return ev(f.value, env, depth + 1);
      const t = c.thisMembers?.get(key);
      if (t) return ev(t, env, depth + 1);
    }
    return ["{this." + key + "}"];
  }
  if (n.object.type === "Identifier") {
    const name = n.object.name;
    const mem = n.file.members.get(name)?.get(key);
    if (mem) return ev(mem, env, depth + 1);
    const r = lookup(name, n);
    if (r?.d.kind === "init") { const v = objProp(r.d.node, key, env, depth); if (v) return v; }
    if (r?.d.kind === "class") {
      const f = r.d.node.body.body.find((m) => m.type === "PropertyDefinition" && m.static && m.key.name === key && m.value);
      if (f) return ev(f.value, env, depth + 1);
    }
    const imp = n.file.imports.get(name);
    if (imp) {
      const x = exportedDecl(imp.from, imp.name, 0);
      if (x?.d.kind === "init") { const v = objProp(x.d.node, key, null, depth); if (v) return v; }
      const m2 = files[imp.from]?.members.get(files[imp.from].exports.get(imp.name))?.get(key);
      if (m2) return ev(m2, null, depth + 1);
    }
  }
  if (key === "length") return ph("len");
  const base = n.object.type === "Identifier" ? n.object.name : "…";
  return ["{" + base + "." + key + "}"];
}
function evCall(n, env, depth) {
  const c = n.callee;
  // webpack config lookup: x.get("API_FOO_URL")
  if (site === "ma" && c.type === "MemberExpression" && c.property.name === "get" && n.arguments[0]?.type === "Literal" && typeof n.arguments[0].value === "string") {
    const v = cfgVal(n.arguments[0].value); if (v != null) return [v];
  }
  if (c.type === "Identifier" && ["encodeURIComponent", "String", "Number", "encodeURI"].includes(c.name) && n.arguments[0]) return ev(n.arguments[0], env, depth + 1);
  if (c.type === "MemberExpression" && !c.computed && ["toString", "toLowerCase", "trim"].includes(c.property.name)) return ev(c.object, env, depth + 1);
  // call to a known function: bind params to caller args and evaluate its single return
  let fn = null; let fenv = env;
  if (c.type === "Identifier") {
    let r = lookup(c.name, c);
    let file = c.file;
    if (!r) { const imp = c.file.imports.get(c.name); if (imp) { r = exportedDecl(imp.from, imp.name, 0); fenv = null; } }
    if (r?.d.kind === "fn") fn = r.d.node;
    else if (r?.d.kind === "init" && isFn(r.d.node)) fn = r.d.node;
  } else if (isFn(c)) fn = c;
  else if (c.type === "MemberExpression" && c.object.type === "ThisExpression") {
    let cl = c; while (cl && cl.type !== "ClassBody") cl = cl.parent;
    const m = cl?.body.find((q) => q.type === "MethodDefinition" && !q.computed && q.key.name === c.property.name);
    if (m) fn = m.value;
  }
  if (fn) {
    const e2 = new Map(env || []);
    e2.set(fn, n.arguments.map((a) => ({ node: a, env })));
    const body = fn.body.type === "BlockStatement" ? fn.body.body.find((s) => s.type === "ReturnStatement")?.argument : fn.body;
    if (body) return ev(body, e2, depth + 1);
  }
  const nm = c.type === "Identifier" ? c.name : c.type === "MemberExpression" && !c.computed ? (c.object.type === "Identifier" ? c.object.name : "…") + "." + c.property.name : c.type;
  return ph("call:" + nm + "()");
}

// ---- find HTTP calls ----
const lineOf = (n) => `${n.file.name}:${n.loc.start.line}:${n.loc.start.column + 1}`;
function visit(n, F) {
  if (!n || typeof n.type !== "string") return;
  if (n.type === "CallExpression" && n.callee.type === "MemberExpression" && !n.callee.computed && METHODS.has(n.callee.property.name) && n.arguments.length) {
    let method = n.callee.property.name.toUpperCase(); let urlNode = n.arguments[0]; let alt = null;
    if (method === "REQUEST") {
      if (urlNode.type === "ObjectExpression") {
        const g = (k) => urlNode.properties.find((p) => p.type === "Property" && (p.key.name || p.key.value) === k)?.value;
        const m = g("method"); alt = m ? ev(m, null).join("|").toUpperCase() : "GET"; urlNode = g("url");
      } else if (n.arguments[1]) { alt = ev(n.arguments[0], null).join("|").toUpperCase(); urlNode = n.arguments[1]; }
    }
    if (urlNode) {
      const outs = ev(urlNode, null);
      for (const u of outs) {
        const routeLike = /\//.test(u) && !/^\{[^}]*\}$/.test(u);
        if (routeLike && !/^(https?:)?\/\/(fonts|www\.google|cdn)/.test(u))
          console.log(JSON.stringify({ site, method: alt || method, url: u, at: lineOf(n) }));
      }
    }
  }
  if (n.type === "CallExpression" && n.callee.type === "Identifier" && n.callee.name === "fetch" && n.arguments[0]) {
    const mo = n.arguments[1]?.type === "ObjectExpression" ? n.arguments[1].properties.find((p) => p.type === "Property" && (p.key.name || p.key.value) === "method") : null;
    for (const u of ev(n.arguments[0], null)) if (/\//.test(u)) console.log(JSON.stringify({ site, method: mo ? ev(mo.value, null).join("|").toUpperCase() : "GET", url: u, at: lineOf(n) }));
  }
  for (const k in n) {
    if (k === "parent" || k === "file" || k === "decls" || k === "thisMembers") continue;
    const v = n[k];
    if (Array.isArray(v)) v.forEach((c) => c && typeof c.type === "string" && visit(c, F));
    else if (v && typeof v.type === "string") visit(v, F);
  }
}
Object.values(files).forEach((F) => visit(F.ast, F));

// ---- second extractor: URL-shaped expressions that are not a plain `http.verb(url)` call (uploads, request("delete",...), URL helpers, bases) ----
const URLISH = /(^|\/)(api\/v3|api\/v1|bff|shnm-portlet|api\/auth|v1|v2|v3)(\/|$)|^https?:\/\/(api|es|www|[a-z]+)\.(wallapop|milanuncios)\.com/;
function litVisit(n) {
  if (!n || typeof n.type !== "string") return;
  if (n.type === "ObjectExpression") {
    const g = (k) => n.properties.find((p) => p.type === "Property" && !p.computed && (p.key.name || p.key.value) === k)?.value;
    const u = g("url"), m = g("method");
    if (u && m && m.type === "Literal") for (const x of ev(u, null)) if (/\//.test(x)) console.log(JSON.stringify({ site, kind: "obj", method: String(m.value).toUpperCase(), url: x, at: lineOf(n) }));
  }
  const top = (n.type === "TemplateLiteral" || (n.type === "BinaryExpression" && n.operator === "+") || (n.type === "Literal" && typeof n.value === "string"));
  if (top && !(n.parent && (n.parent.type === "TemplateLiteral" || (n.parent.type === "BinaryExpression" && n.parent.operator === "+")))) {
    const pc = n.parent;
    const asArg0 = pc && pc.type === "CallExpression" && pc.arguments[0] === n && pc.callee.type === "MemberExpression" && METHODS.has(pc.callee.property.name);
    if (!asArg0) for (const x of ev(n, null)) {
      const rel = x.replace(BASE, "");
      if (/^(api\/(v3|auth)|bff\/|shnm-portlet\/)/.test(rel) || (BASE && x.startsWith(BASE))) {
        let hint = "?"; let q = n;
        while (q && !isFn(q)) { if (q.type === "CallExpression" && q.callee.type === "MemberExpression" && q.callee.property.name === "request" && q.arguments[0]?.type === "Literal") { hint = String(q.arguments[0].value).toUpperCase(); break; } q = q.parent; }
        console.log(JSON.stringify({ site, kind: "lit", method: hint, url: x, at: lineOf(n) }));
      }
    }
  }
  for (const k in n) {
    if (k === "parent" || k === "file" || k === "decls" || k === "thisMembers") continue;
    const v = n[k];
    if (Array.isArray(v)) v.forEach((c) => c && typeof c.type === "string" && litVisit(c));
    else if (v && typeof v.type === "string") litVisit(v);
  }
}
if (process.env.LITERALS) Object.values(files).forEach((F) => litVisit(F.ast));
