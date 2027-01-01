## Errors (docs/copy.md). Key: error- plus the code the API or
## the transport sends (backend tracker/api/errors.py ErrorCode). An error says
## what happened, then the next step, or says next=none.

# kind=error
error-generic = Couldn't do that. Try again.
# kind=error note="The API did not answer at all: down, or the app is not running"
error-offline = RoleBand isn't answering. Check that RoleBand is running, then try again.
# kind=error note="The API answered with a failure it did not explain"
error-server = Something went wrong. Try again.
# kind=error note="The request was malformed: a defect, not the person's doing"
error-invalid-input = Couldn't use that request. Try again.

## Something named does not exist
# kind=error next=none
error-job-not-found = This role no longer exists.
# kind=error next=none
error-company-not-found = That company can't be found.
# kind=error next=none
error-company-profile-not-found = There's no profile for that company.
# kind=error next=none
error-local-model-not-found = That model isn't saved anymore.
# kind=error
error-cloud-model-not-found = That AI provider isn't saved anymore. Add one in Settings › AI.
# kind=error next=none
error-notification-not-found = That notification is gone.
# kind=error next=none
error-activity-entry-not-found = That entry isn't in the activity log.
# kind=error next=none
error-link-not-found = Those postings aren't linked anymore.
# kind=error next=none note="Allow or Revoke access on an assistant app's card, when the app's access had already changed (in another window, or the app connected again): the card then shows its access as it is now"
error-credential-not-found = That app's access has already changed.
# kind=error next=none
error-suggestion-not-found = That suggestion is gone.
# kind=error next=none
error-recipe-not-found = That recipe is gone.
# kind=error next=none
error-rule-not-found = That exclusion is gone.
# kind=error next=none
error-fit-band-not-found = That fit grade can't be found.
# kind=error
error-schedule-not-found = That company has no schedule yet. Try again when the scan ends.
# kind=error next=none
error-page-not-found = There's nothing here.
# kind=error next=none note="The role is neither starred nor past Considering"
error-application-not-found = That role isn't in your pipeline anymore.
# kind=error next=none
error-comment-not-found = That comment is gone.
# kind=error next=none
error-interview-not-found = That interview is gone.
# kind=error next=none
error-step-not-found = That next step is gone.
# kind=error next=none note="The CV or cover letter asked for was discarded, or belongs to another role"
error-document-not-found = That file is gone.
# kind=error next=none note="Undo after Mark as sent, for an application that is no longer marked sent"
error-submission-not-found = That application isn't marked as sent anymore.
# kind=error next=none note="Undo of a stage move the role's history no longer holds"
error-move-not-found = That move can't be undone anymore.
# kind=error next=none
error-plugin-not-found = That plugin isn't installed anymore.

## What was asked cannot be done, and why
# kind=error next=none note="The site's robots rules or bot wall; same words as the consent dialog"
error-careers-page-refused = That careers site limits automated collection, so it can't be added.
# kind=error note="Raised only when moving a company to a new careers page, so the link was just pasted or picked"
error-careers-page-unreachable = That page isn't loading. Check the link, or try another.
# kind=error next=none
error-company-conflict = That company is already on the list.
# kind=error
error-company-refused = Couldn't add that company. Check the link and try again.
# kind=error next=none
error-consent-required = Following that company needs your answer to its warning first.
# kind=error
error-scope-refused = Couldn't save your answers. Try again.
# kind=error
error-schedule-refused = Couldn't move that scan. Try again.
# kind=error next=none note="$companies is a list of company names. Scanning them is paused or turned off, which stops Scan now and the schedule alike: nothing the person can do here changes it"
error-scheduling-unavailable = Scanning is paused or turned off for { $companies }.
# kind=error note="Moving a company's quick scan on the Schedule dial when its source has none: its full scan can be moved there instead"
error-discovery-unsupported = { $company } has no quick scan. Move its full scan instead.
# kind=error
error-manual-scan-queued = A scan from Scan now is still queued. Try again when the scan ends.
# kind=error
error-switch-running = The ranking is already updating. Try again when it ends.
# kind=error next=none
error-switch-not-started = The change is saved. Ranking updates on the next scan.
# kind=error next=none
error-no-switch-running = Nothing is updating now.
# kind=error
error-switch-not-stopped = Couldn't stop the update, and your model choice is unchanged. Try again.
# kind=error note="Saving a stock price key: Tiingo answered that the key is not valid"
error-price-key-refused = Tiingo refused this key, so it wasn't saved. Check it in your Tiingo account and try again.
# kind=error next=none
error-switch-not-managed = This update wasn't started here, so it can't be stopped here.
# kind=error next=none
error-server-not-managed = This local AI server can't be started or stopped from here.
# kind=error
error-model-unreachable = Couldn't reach the model. Check that it is running, then try again.
# kind=error
error-local-models-off = Your own model is off. Turn it on in Settings › AI.
# kind=error
error-ai-egress-off = AI providers are off. Turn them on in Settings › AI.
# kind=error
error-no-local-model = Your own model isn't set up. Add one in Settings › AI.
# kind=error next=none note="Saving an AI connection after an update: the saved connections no longer validate, so the save was refused and nothing was lost"
error-model-profiles-unreadable = Your model settings couldn't be read. Nothing was changed.
# kind=error next=none note="Saving or testing an AI connection after its server address was changed with the key field left blank: the saved key is for the previous server and is not sent to the new one. The message is itself the instruction"
error-key-saved-for-another-address = The saved key is for the previous address. Enter the key for this one.
# kind=error next=none
error-link-to-itself = A posting can't be linked to itself.
# kind=error next=none
error-already-linked = These postings are already linked.
# kind=error
error-verdict-decided = You already decided these. Change it under Decided.
# kind=error next=none
error-pair-refused = These postings can't be linked.
# kind=error next=none
error-not-a-member = That posting isn't in this set anymore.
# kind=error next=none
error-suggestion-decided = You already answered that suggestion.
# kind=error next=none note="Accepting or dismissing a proposed change to the interview rounds that was answered already, here or in another window"
error-proposal-answered = You already answered that proposal.
# kind=error note="Accepting a proposed interview round whose calendar invite moved after the page showed it; the page then shows the proposal as it is now"
error-proposal-changed = That proposal changed while you were looking at it. Try again.
# kind=error next=none note="Accepting or dismissing a proposed change to the interview rounds that is gone, with its round or its role"
error-proposal-not-found = That proposal is gone.
# kind=error next=none
error-last-world = Keep at least one world on your radar.
# kind=error
error-recipe-invalid = That recipe has problems. Fix them and try again.
# kind=error next=none
error-recipe-conflict = That company is already scanned another way.
# kind=error
error-usage-catalogue-changed = What's shared changed while you were choosing. Try again.
# kind=error next=none note="Editing or deleting a comment an assistant app wrote"
error-comment-not-yours = Only your own comments can be changed.
# kind=error next=none note="A notes save started from notes that were changed elsewhere meanwhile, by the person's assistant or another window. The notes page merges both and saves again on its own, so this is said only where a page does not"
error-notes-moved = These notes were changed elsewhere since they were opened.
# kind=error next=none note="A change of where the Top picks checks look, started from values changed elsewhere meanwhile, by the person's assistant or another window. The dialog shows the values as they are now"
error-picks-scope-moved = Where the checks look was changed elsewhere since you opened it. It now shows the new values.
# kind=error next=none note="A change of where the Top picks checks look that is refused: $reason is empty_filter when it leaves a filter with nothing chosen, and that message is itself the instruction; any other reason ends with Try again"
error-picks-scope-refused = { $reason ->
    [empty_filter] That change leaves a filter with nothing chosen. Choose at least one value in each.
   *[other] Couldn't save that change. Try again.
}

## Plugins: what an install allows, and what the person saw
# kind=error next=none
error-plugin-not-runnable = That plugin runs only once it's approved and turned on.
# kind=error
error-plugin-running = That plugin is already updating. Try again when it ends.
# kind=error note="The plugin's code or permissions changed after the approval dialog opened"
error-plugin-approval-stale = That plugin changed since you looked at it, so it isn't approved. Try again.
# kind=error next=none
error-plugin-still-enabled = A plugin's data can be removed only while it's turned off.
# kind=error note="The typed confirmation did not match the name the dialog asked for"
error-plugin-confirm-mismatch = What you typed doesn't match the name shown. Try again.
# kind=error note="Remove data, refused while estimates still read the plugin's data (its turn-off has not finished updating them)"
error-plugin-estimates-moving = Estimates are still updating to leave its data out. Try again when it ends.
# kind=error note="A pin refused on company size while a plugin answers it: a pin is RoleBand's own, and RoleBand's own isn't shown there"
error-field-answered-by-plugin = A plugin provides this while it's on, so a value you set here wouldn't show. Turn it off in Settings › Plugins.
# kind=error
error-engine-locked = Couldn't reconnect. Open your Radar from the app.

# kind=error next=none note="The scheduling refusal when it arrives with no company names, such as from the Schedule dial. Scanning is paused or turned off, which stops Scan now and the schedule alike: nothing the person can do here changes it"
error-scheduling-unavailable-unnamed = Scanning is paused or turned off for this company.

# kind=sentence same-as=companies-add-more-companies-try-again note="The next step after a failure its error does not explain, after the screen's own first sentence: Couldn't save your decision. Try again."
error-try-again = Try again.
# kind=error note="A CV or cover letter file the engine does not keep: a kind it does not take, empty, or too large. $reason is unsupported_type, empty, too_large or not_base64"
error-document-refused = { $reason ->
        [unsupported_type] A CV or letter is a PDF, Word, OpenDocument, RTF, text or Markdown file. Try again.
        [too_large] A CV or letter is at most 10 MB. Try again.
        [empty] That file is empty. Try again.
       *[other] Couldn't read that file. Try again.
    }
# kind=error next=none note="A CV or letter given to a role that has one waiting to be sent, from another window; the page shows the one it has"
error-document-held = This role has one ready to send already. Replace it from its page.
# kind=error next=none note="A replace or discard of a CV or letter that went with an application: that copy is kept as it was sent"
error-document-sent = That copy went with an application, so it stays as it was.
# kind=error next=none note="Mark as sent when the role has no CV or letter waiting to be sent"
error-nothing-to-send = There's no CV or letter waiting to be sent.
# kind=error next=none note="Undo after Mark as sent, refused because a newer CV or letter of the same kind now waits to be sent; or Undo after Use this CV, refused because a newer draft waits for review"
error-draft-held = A newer one is here already. Discard it first to undo.
# kind=error next=none note="Undo of a stage move, refused because the role has moved on or left the pipeline, in another window or by the person's assistant"
error-moved-since = This role has moved again since, so it stays where it is.
# kind=error next=none note="An offer write that started from an offer changed elsewhere meanwhile, by the person's assistant or another window; the page reads it again"
error-offer-moved = This offer was changed elsewhere since it was opened.
# kind=error note="The Stock tab's offer given to a role that has an offer already; the page reads again and shows that offer with its Remove control"
error-offer-held = This role has an offer already. Remove it first, then try again.
# kind=error next=none note="The Stock tab's offer was asked for after it was removed"
error-offer-not-found = The Stock tab holds no offer anymore.
# kind=error next=none note="Settings › AI, What you told your assistant: the line the person changed is not there any more, or an assistant corrected it since; the list is read again and shows what is"
error-told-not-found = That was corrected or deleted elsewhere.
