# Permissions and roles

> Draft for Phase 1 of the NoteFlow support agent. Fictional product; NoteFlow itself is a proposed example product, not confirmed yet. The roles below are proposed defaults, not confirmed yet. Supports eval Q12 (check your permission before treating a shared-notebook problem as a sync problem) and Q13 (what happens to access when a note moves). See also: "Sharing a note", "Sharing a notebook", "Commenting".

## The roles

There are two roles for someone a note or notebook is shared with, plus the owner.

| Role | Can do |
|---|---|
| **Viewer** | Read the notes, search inside the shared notebook, and add comments. |
| **Editor** | Everything a Viewer can do, plus edit notes, add new notes to a shared notebook, organise notes and tags, and resolve comments. |
| **Owner** | The person who created the note or notebook, or who it was shared from. Only the owner can share it with more people, change someone's permission, remove someone, or delete the shared notebook. |

## What Editors cannot do

An Editor cannot:

- Share the note or notebook with anyone else, or change anyone's permission.
- Remove another person from a shared note or notebook.
- Delete a shared notebook. (Deleting a single note inside a shared notebook sends that note to Trash, as usual — see "Restoring a deleted note".)

If you need to do one of these things and you are not the owner, ask the owner.

## Check your permission

If you are not sure what you can do with a shared notebook:

1. Open the notebook and choose **Share**.
2. Find your own name in the list — your role is shown next to it.
3. If your name is not in the list, the notebook was not shared with the account you are signed in to. Check you are using the email address the invite was sent to.

This check matters before treating a problem as a sync problem: if other people can see new changes in a notebook but you cannot, on any device, check your permission first — see "Sync on mobile and desktop".

## Changing a permission

Only the owner can change a permission: open the note or notebook, choose **Share**, and pick a new role for that person. The change takes effect the next time NoteFlow syncs — see "How sync works".

- Changing an Editor to a Viewer stops them editing immediately after the change syncs. Any edits they already made stay.
- Removing a person removes their access immediately after the change syncs. Their own notes are not affected.
