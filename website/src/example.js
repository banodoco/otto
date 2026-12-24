// Short illustrative excerpts. The last link leads to public, first-party evidence.
const examples = {
  records: {
    title: 'What a new agent reads',
    rows: [
      [
        'vision.md',
        'People are locked out. Get every sign-in fix reviewed within an hour. The reviewer must be someone other than the author.',
      ],
      ['gaps/review.md', 'The last fix waited three hours. One reviewer had six requests.'],
      [
        'projects/review/plan.md',
        'Test a backup reviewer for one week. Compare wait times and verify independent sign-off on every fix.',
      ],
      [
        'projects/review/tasks.md',
        'Map the current queue. Propose a backup route. Wait for the owner’s approval before starting the trial.',
      ],
    ],
    link: ['How Otto captures intent', 'blob/main/guidance/stand-up.md'],
  },
  handoff: {
    title: 'A new route for reviews',
    rows: [
      [
        'Role · Author',
        'The agent who wrote the fix can request a review. Only an independent reviewer can sign off.',
      ],
      [
        'Workstream · When a fix is ready',
        'The author posts the pull request in a GitHub Issue. The reviewer replies there. The author records the outcome in the project files.',
      ],
      [
        'Proposal · Change the workstream',
        'The queue is full. An agent opens a pull request to call a backup reviewer after 30 minutes.',
      ],
      [
        'GitHub Actions · Check the change',
        'Otto checks that the project links to an existing gap. The checks pass. You decide whether to try the new rule.',
      ],
    ],
    link: ['Read the operating contract', 'blob/main/guidance/operating-contract.md'],
  },
  trial: {
    title: 'Did the change help?',
    rows: [
      [
        'projects/review/inputs.md',
        'After a three-hour wait, you approved a one-week trial with a backup reviewer. Independent review stays mandatory.',
      ],
      [
        'Next fix · 42 minutes',
        'After 30 minutes the author called the backup. A second agent signed off 12 minutes later.',
      ],
      [
        'Decision · Keep measuring',
        'One fix met the goal. Compare the full week of review times and signatures before making the change permanent.',
      ],
      [
        'Audit trail · GitHub',
        'Read the request in the Issue, the rule change in the pull request and the outcome in the project files.',
      ],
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
export function openExample(kind) {
  const example = examples[kind]
  dialog.querySelector('#example').innerHTML = `
    <div class="example-kicker">Example · Sign-in fixes</div>
    <h2 id="modal-heading">${example.title}</h2>
    <dl>${example.rows.map(([heading, body]) => `<dt>${heading}</dt><dd>${body}</dd>`).join('')}</dl>
    <a target="_blank" rel="noopener" href="https://github.com/banodoco/otto/${example.link[1]}">${example.link[0]} <svg class="out"><use href="#external"/></svg></a>`
  dialog.showModal()
  dialog.scrollTop = 0
}
