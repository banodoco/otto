# Projects

Use the current installed Otto project-template inventory rather than copying an old common pack. Standard is the default; choose loop when you need its standing task and rounds document. The common pack is plan.md, inputs.md and tasks.md; the selected manifest supplies any required additional documents. Create a stable lowercase kebab-case project folder, and fill the documents in place. Template availability is not a live project or authorization to begin one. Keep project-specific drafts, evidence and other non-pack files in that same directory, beside `plan.md`, `inputs.md` and `tasks.md`, and link to them from the relevant project record. Create the project folder before linking a gap to it.

Set the plan's Status field to `active` to identify active work. Under `## Owner decisions` in inputs.md, write one top-level `- [ ]` item per open decision (including options and recommendation as useful). When resolved, retain the actual choice, date and evidence on that item and change it to `- [x]`. Refresh the workspace's now view after updating project records.

The shared creation mechanism is `otto.templates.create_project`; for an authorized fresh project, use the Python interpreter in which Otto is installed. For example, from the workspace:

~~~sh
python3 -c 'from otto.config import load_workspace; from otto.templates import create_project; create_project(load_workspace("."), "sample", template="loop")'
~~~

The setup boundary can preview the same resources through `project_template_files`. It must not recreate or overwrite existing projects during an upgrade. Contribution form content and setup belong to CA-5/CA-4; release/lane, catalog and qualification composition belong to RD-2/RD-5. They reuse the same setup/template boundary. Their availability does not enable automation, enroll a project, start a run, or authorize publication. Speed and sweep stay local until a second concrete common use and discriminating proof justify optional manifests.
