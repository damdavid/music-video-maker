import { useState } from "react";

/** One lyric line's words, to correct. Nothing changes until Enter or leaving the box, so half-typed words never lose their times. */
export function LineText({ text, onSave }: { text: string; onSave: (text: string) => void }) {
  const [draft, setDraft] = useState(text);
  const save = () => {
    if (draft.trim() && draft.trim() !== text) onSave(draft);
    else setDraft(text);
  };
  return (
    <label className="form-row">
      <span className="field-label">Correct the words (selected line)</span>
      <input value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={save} onKeyDown={(e) => {
          if (e.key === "Enter") e.currentTarget.blur();
          else if (e.key === "Escape") setDraft(text);
        }}
      />
      <span className="hint">Press Enter to save. The timing stays as it is, and the same line under Words and sections is corrected too.</span>
    </label>
  );
}
