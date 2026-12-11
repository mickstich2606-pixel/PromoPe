/** The ROIzor wordmark, served from /public as an SVG. Which file shows is a theme token (--logo in tokens.css):
 *  dark mode uses a lighter lavender of the same purple, since the brand purple all but disappears on a dark
 *  background. So the theme toggle swaps it along with every other colour, and nothing here knows the theme */
export function Logo({ height = 28 }: { height?: number }) {
  return <span role="img" aria-label="ROIzor" className="logo" style={{ height, width: Math.round((height * 182) / 39) }} />;
}
