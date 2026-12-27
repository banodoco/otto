// The same native popover opens beside the current trigger. It keeps all
// destinations ordinary links, including when reading the offline file.
export function setupDirectory() {
  const panel = document.querySelector('#workspaces')
  const sources = [...document.querySelectorAll('button[popovertarget="workspaces"]:not(.close)')]
  let anchor = sources[0]
  function place() {
    if (!panel.matches(':popover-open')) return
    const box = anchor.getBoundingClientRect()
    const inset = Math.min(12, 0.03 * innerWidth)
    const lower = innerHeight - box.bottom - 10 - inset
    const upper = box.top - 10 - inset
    // At the end of the journey the links sit below the globe on a
    // monitor, above it on a phone. Keep the invoking control visible.
    const topSide = upper > lower
    const space = Math.floor(Math.max(upper, lower))
    panel.style.maxHeight = Math.max(100, space) + 'px'
    const { width, height } = panel.getBoundingClientRect()
    const y = topSide ? box.top - height - 10 : box.bottom + 10
    const x = box.right - width
    panel.style.left = Math.max(inset, Math.min(x, innerWidth - width - inset)) + 'px'
    panel.style.top = Math.max(inset, Math.min(y, innerHeight - height - inset)) + 'px'
  }
  for (const trigger of sources)
    trigger.addEventListener('click', () => {
      anchor = trigger
    })
  panel.addEventListener('beforetoggle', (e) => {
    if (e.newState === 'open') requestAnimationFrame(place)
  })
  panel.addEventListener('toggle', (e) => {
    if (e.newState === 'open') {
      panel.scrollTop = 0
      place()
    }
  })
  // The native tab sequence follows the invoking button even though
  // the panel lives at the end of the document. Reverse traversal can
  // leave from that button without ever focusing a link in the panel.
  document.addEventListener('focusin', (e) => {
    if (panel.matches(':popover-open') && !panel.contains(e.target) && e.target !== anchor)
      panel.hidePopover()
  })
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Tab' || !e.shiftKey || !panel.matches(':popover-open')) return
    if (e.target === anchor) panel.hidePopover()
    else if (e.target === panel.querySelector('.close')) {
      e.preventDefault()
      panel.hidePopover()
      anchor.focus({ preventScroll: true })
    }
  })
  new ResizeObserver(place).observe(panel)
  addEventListener('resize', place)
  addEventListener(
    'scroll',
    () => {
      if (panel.matches(':popover-open')) panel.hidePopover()
    },
    { passive: true },
  )
}
