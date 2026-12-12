import { flagNames } from "./payment-flags.js";
import { parseSearchTokens } from "../vendor/rich-input/utils/query-parser.js";

export function searchFields(summary) {
  const { fields, years, departments } = summary.payment_search;
  return new Map([
    ["vendor", []], ["flag", flagNames], ["threshold", []],
    ...(fields.description ? [["description", []]] : []),
    ["fy", years.map(y => String(y.fy)).reverse()],
    ["category", summary.payments.categories.map(c => c.name)],
    ...(fields.department ? [["department", departments]] : []),
    ...(fields.reference ? [["ref", []]] : []),
    ["min", []], ["max", []], ["from", []], ["to", []],
  ]);
}

function term(token, fields) {
  const key = token.keywordLower;
  if (!key) {
    const value = token.raw.slice(token.operator ? 1 : 0);
    if (!value) throw Error("Add a word or filter after the minus sign.");
    return { key: "text", value, exclude: !!token.operator };
  }
  if (!fields.has(key)) throw Error(`Unknown filter “${key}”. See Search syntax for available filters.`);
  if (!token.isClosed) throw Error(`Close the quote after ${key}:.`);
  let value = token.innerValue.trim();
  if (!value) throw Error(`Enter a value after ${key}:.`);
  const options = fields.get(key);
  if (options.length) {
    value = options.find(v => v.toLowerCase() === value.toLowerCase());
    if (!value) throw Error(`Choose a listed value for ${key}: and quote values with spaces.`);
  }
  if (["min", "max"].includes(key) && !/^-?\d+(\.\d{1,2})?$/.test(value))
    throw Error("Enter dollars without commas or a dollar sign, such as 1500.25.");
  if (["from", "to"].includes(key) && (!/^\d{4}-\d\d-\d\d$/.test(value) ||
      !Number.isFinite(Date.parse(value)) || new Date(value).toISOString().slice(0, 10) !== value))
    throw Error("Enter a valid date in YYYY-MM-DD format.");
  return { key, value, exclude: !!token.operator };
}

// AND (including adjacent terms) binds more tightly than OR. Keep source spans
// so editing a dropdown never rewrites the inside of a boolean expression.
export function parsePaymentSearch(raw, fields) {
  if (raw.length > 1000) throw Error("Shorten the search to 1,000 characters.");
  const tokens = parseSearchTokens(raw, "-", "AND OR", "()").filter(t => t.type !== "whitespace");
  let i = 0;
  const peek = () => tokens[i]?.raw;
  function atom() {
    const t = tokens[i++];
    if (!t || t.type === "combinator" || t.raw === ")") throw Error("Expected a word or filter. Check AND, OR and parentheses.");
    if (t.raw !== "(") return { ...term(t, fields), raw: t.raw };
    const node = either();
    if (peek() !== ")") throw Error("Add a closing parenthesis.");
    return { ...node, raw: raw.slice(t.start, tokens[i++].end) };
  }
  function combine(op, read) {
    const start = tokens[i]?.start;
    const children = [read()];
    while (peek() && peek() !== ")" && (op === "OR" ? peek() === "OR" : peek() !== "OR")) {
      if (peek() === op) i++;
      children.push(read());
    }
    return children.length === 1 ? children[0] : { op, children, raw: raw.slice(start, tokens[i-1].end) };
  }
  const either = () => combine("OR", () => combine("AND", atom));
  if (!tokens.length) return {};
  const tree = either();
  if (i !== tokens.length) throw Error("Remove the extra closing parenthesis.");
  return tree;
}

export function splitSearch(raw, fields) {
  const tree = parsePaymentSearch(raw, fields);
  const filters = {};
  const rest = [];
  for (const node of tree.op === "AND" ? tree.children : tree.raw ? [tree] : []) {
    if (node.op || node.exclude || ["vendor", "description", "text", "flag"].includes(node.key)) rest.push(node);
    else {
      if (filters[node.key]) throw Error(`Use OR between alternative ${node.key}: values.`);
      filters[node.key] = node.value;
    }
  }
  if (rest.length) {
    const simple = rest.every(n => n.key === "text" && !n.exclude && n.raw === n.value);
    filters[simple ? "q" : "expr"] = rest.map(n => n.raw).join(" ");
  }
  return filters;
}

export function formatSearch({ q, expr, ...filters }) {
  const parts = Object.entries(filters).filter(([k,v]) => v && !(k === "fy" && v === "all"))
    .map(([k,v]) => k + ":" + (/[\s()']/.test(v) ? '"' + v + '"' : v));
  let text = expr;
  if (expr && parts.length && expr.length <= 1000) {
    let depth = 0;
    for (const { raw } of parseSearchTokens(expr, "-", "AND OR", "()")) {
      if (raw === "(") depth++;
      if (raw === ")") depth--;
      if (raw === "OR" && !depth) {
        text = "(" + expr + ")";
        break;
      }
    }
  }
  return [q, text, ...parts].filter(Boolean).join(" ");
}
