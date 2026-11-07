/**
 * Remounts on every navigation, unlike layout.tsx which persists.
 *
 * That difference is the whole point: it gives each route an entrance, so moving between
 * Status, Share and Privacy reads as one site responding rather than four documents
 * replacing each other. The masthead stays put while the body under it changes.
 */
export default function Template({ children }: { children: React.ReactNode }) {
  return <div className="route">{children}</div>;
}
