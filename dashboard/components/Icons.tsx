type IconName = "arrow" | "back" | "chat" | "check" | "chevron" | "close" | "screen";

const paths: Record<IconName, string> = {
  arrow: "M4 8h8m-3-3 3 3-3 3",
  back: "M12 8H4m3-3-3 3 3 3",
  chat: "M3 3.5h10a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1H7l-4 3v-3a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1Z",
  check: "m3 8 3 3 7-7",
  chevron: "m4 6 4 4 4-4",
  close: "m4 4 8 8m0-8-8 8",
  screen: "M2 3h12v8H2zM5.5 14h5M8 11v3",
};

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  return (
    <svg viewBox="0 0 16 16" width={size} height={size} aria-hidden="true">
      <path d={paths[name]} fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
