import { chunkOnce } from "./notesEditorChunk";

/* A posting's Workspace is a chunk of its own, so a posting outside the
 * pipeline never loads it. It is asked for while a role in the pipeline is
 * read, and drawn the moment it is here: a `lazy` component would hold its
 * fallback on screen for a fixed time after that, a gap in which the side
 * column stands without the blocks that lead it. */

const workspace = chunkOnce(() => import("./PostingWorkspace").then((chunk) => chunk.default));

/** The Workspace's page, if its chunk is already here. */
export const postingWorkspaceNow = workspace.now;

/** Asks for the Workspace's chunk. */
export const loadPostingWorkspace = workspace.load;
