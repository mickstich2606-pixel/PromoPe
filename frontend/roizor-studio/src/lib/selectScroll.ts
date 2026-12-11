/*
 * affectUI's Select re-measures its open list on every scroll in the page (a capture listener on window), and each
 * re-measure scrolls the highlighted option back into view. Scrolling the list itself counts too, so the list kept
 * snapping back to the highlighted option and shook instead of scrolling.
 *
 * The list's own scroll doesn't move it, so it needn't re-measure. This listener runs first (it's added before any
 * Select mounts) and stops a scroll that comes from inside an open list. Page scrolls still reach the Select.
 * src/components/ui/ is left as it is, since `npm run ui:add` overwrites it.
 */
export function steadySelectScroll() {
  window.addEventListener(
    "scroll",
    (e) => {
      if (e.target instanceof Element && e.target.closest(".ui-sel__list")) e.stopImmediatePropagation();
    },
    true,
  );
}
