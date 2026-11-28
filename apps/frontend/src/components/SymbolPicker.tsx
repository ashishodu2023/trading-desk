import { useEffect, useId, useState } from "react";
import { normalizeSymbol, SUGGESTED_SYMBOLS } from "../symbols";

export function SymbolPicker({
  value,
  onChange,
  options,
  label = "Symbol",
  id,
  placeholder = "Type any ticker",
}: {
  value: string;
  onChange: (symbol: string) => void;
  options?: string[];
  label?: string;
  id?: string;
  placeholder?: string;
}) {
  const autoId = useId();
  const fieldId = id || autoId;
  const listId = `${fieldId}-suggestions`;
  const suggestions = options?.length ? options : [...SUGGESTED_SYMBOLS];
  const [draft, setDraft] = useState(normalizeSymbol(value, ""));

  useEffect(() => {
    setDraft(normalizeSymbol(value, ""));
  }, [value]);

  function commit(raw: string) {
    const next = normalizeSymbol(raw, "");
    setDraft(next);
    if (next) onChange(next);
  }

  return (
    <label className="chart-symbol" htmlFor={fieldId}>
      {label}
      <input
        id={fieldId}
        list={listId}
        value={draft}
        placeholder={placeholder}
        maxLength={12}
        autoComplete="off"
        spellCheck={false}
        aria-label={label}
        onChange={(event) => setDraft(normalizeSymbol(event.target.value, ""))}
        onBlur={() => commit(draft)}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            event.preventDefault();
            commit(draft);
          }
        }}
      />
      <datalist id={listId}>
        {suggestions.map((symbol) => (
          <option key={symbol} value={symbol} />
        ))}
      </datalist>
    </label>
  );
}
