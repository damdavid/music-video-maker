type Props<T extends string> = { value: T; tabs: readonly (readonly [T, string])[]; onChange: (v: T) => void; label: string };

export function Tabs<T extends string>({ value, tabs, onChange, label }: Props<T>) {
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map(([id, name]) => (
        <button key={id} role="tab" aria-selected={id === value} className={id === value ? "on" : undefined} onClick={() => onChange(id)}>
          {name}
        </button>
      ))}
    </div>
  );
}
