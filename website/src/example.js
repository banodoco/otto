// Short illustrative excerpts. The last link leads to public, first-party evidence.
const examples = {
  records: {
    title: 'What the next agent reads',
    rows: [
      ['vision.md · Goal', 'When sign-in breaks, get a second agent to review each fix within an hour.'],
      ['Why', 'Get people back into their accounts without weakening security.'],
      ['What must stay true', 'The author can’t approve their own fix.'],
      ['How we’ll know', 'Record who requested the review, who approved it and when.'],
    ],
    link: ['How Otto captures intent', 'blob/main/guidance/stand-up.md'],
  },
  handoff: {
    title: 'Inside the queue',
    rows: [
      ['Role · Author', 'Request a review. Leave sign-off to another agent.'],
      [
        'Workstream · When a fix is ready',
        'Post the pull request in a GitHub Issue. The reviewer replies there. Record the outcome in the project files.',
      ],
      ['GitHub Issue · Author', 'Three fixes went to one reviewer. The last waited three hours.'],
      ['gaps/review.md', 'One reviewer can’t always meet the one-hour goal.'],
    ],
    link: ['Read the operating contract', 'blob/main/guidance/operating-contract.md'],
  },
  trial: {
    title: 'Call a backup reviewer',
    rows: [
      ['Workstream · Proposed addition', 'After 30 minutes without a review, call the backup.'],
      ['Unchanged', 'The author can’t sign off. The one-hour goal still stands.'],
      ['GitHub Actions · Check passed', 'The project links to the recorded delay in gaps/review.md.'],
      ['Your call', 'Try the change on one fix. Compare the wait and check who signed off.'],
    ],
    link: ['How Otto checks the rules', 'blob/main/dev/vision.md#3-enforced-by-ci'],
  },
  result: {
    title: 'Did the change help?',
    rows: [
      [
        'projects/review/inputs.md',
        'You approved a backup reviewer for one fix. The previous fix waited three hours for review.',
      ],
      ['GitHub Issue · 30 minutes', 'The author called the backup.'],
      ['Review · 42 minutes', 'An independent reviewer signed off 12 minutes later.'],
      ['Decision · Keep measuring', 'One fix met the goal. Compare more reviews before keeping the rule.'],
    ],
    link: [
      'See a real improvement in Otto',
      'blob/main/dev/projects/live-improvement-loop/rounds.md#rounds',
    ],
  },
}
const dialog = document.querySelector('dialog')
dialog.querySelector('.close').onclick = () => dialog.close()
dialog.addEventListener('click', (e) => {
  if (e.target !== dialog) return
  const r = dialog.getBoundingClientRect()
  if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dialog.close()
})
// One history entry for the sheet. Phone Back closes it without changing
// chapters. Forward restores the same sheet, including a trial result.
let invoker
addEventListener('popstate', ({ state }) => {
  if (state?.example && Object.hasOwn(examples, state.example)) return showExample(state.example)
  if (dialog.open) dialog.close()
  // Fragment navigation in mobile Chromium can clear the focus restored
  // by <dialog> just after popstate. Only repair an otherwise lost focus.
  const source = invoker
  invoker = undefined
  if (source)
    requestAnimationFrame(() => {
      if (!dialog.open && !source.closest('[inert]') && document.activeElement === document.body)
        source.focus({ preventScroll: true })
    })
})
dialog.addEventListener('close', () => {
  if (history.state?.example && !dialog.open) history.back()
})
if (history.state?.example) history.replaceState(null, '')
export function openExample(kind, button) {
  invoker = button
  history.pushState({ example: kind }, '')
  showExample(kind)
}
function showExample(kind) {
  invoker ??= document.querySelector(kind === 'result' ? '#trial' : '[data-example="' + kind + '"]')
  const example = examples[kind]
  dialog.querySelector('#example').innerHTML = `
    <div class="example-kicker">Example · Sign-in fixes</div>
    <h2 id="modal-heading">${example.title}</h2>
    <dl>${example.rows.map(([heading, body]) => `<dt>${heading}</dt><dd>${body}</dd>`).join('')}</dl>
    <a target="_blank" rel="noopener" href="https://github.com/banodoco/otto/${example.link[1]}">${example.link[0]} <svg class="out"><use href="#external"/></svg></a>`
  dialog.showModal()
  dialog.querySelector('#example').scrollTop = 0
}
