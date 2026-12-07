# Legacy Keeper User Guide

Legacy Keeper helps capture knowledge from experienced or retiring colleagues,
review the notes, and make approved knowledge searchable. This guide describes
the current app workflow.

For implementation details, model prompts, local storage, and operations, see
the [technical guide](./TECHNICAL_GUIDE.md).

## Start the app

The page will be run as a service on a machine and be accessed from a URL through
the browser.

After dismissing the welcome screen, the home page shows a chart of distinct
topics discussed and interview sessions with at least one answer, alongside a
pie chart showing each person's share of the distinct topics captured for them.
Topic labels that differ only by capitalization are counted once.

## Create or load a person's profile

1. On the home page, choose **Capture Knowledge**.
2. In the sidebar, either select a person under **Load existing** or expand
   **New / edit profile** to create a profile.
3. Enter the person's name, role, optional product or service context, time
   until retirement, and target session length (5 minutes minimum; 10 minutes
   by default), then choose **Save profile**. There is no topic list to prepare.

Use the same profile when returning to interview the same person. Each person's
profile, interview sessions, and notes are stored separately.

## Conduct multiple interviews

The interviewer asks what the person would like to discuss at the start of each
session. Topics are captured as they come up. A person can have as many sessions
as needed, including multiple sessions about the same topic.

The interviewer uses the persona of a seasoned IT professional with 30 years
of experience. It aims to ask thoughtful follow-ups grounded in the person's
answers, exploring reasoning, decision points, exceptions, and handoffs while
varying its questions instead of repeating a fixed script.

1. Select the person in **Load existing**.
2. Select **Start open-topic interview**. The first question asks what topic
   they would like to discuss today.
3. Conduct the conversation in the central message panel. New messages scroll
   into view automatically. Type in the bottom composer and press **Enter** to
   send; use **Shift+Enter** for a new line. Select **Dictate** to speak
   instead. The app records topics and notes under this person's profile as
   the discussion unfolds.
4. If you need to stop and continue later, select **Pause / save progress**.
   The interview is saved and appears under **Resume a saved interview**.
   Select its resume button to continue; paused time does not count toward the
   session length.
5. To end early or start wrapping up, select **End now**. The interviewer
   asks for final comments or open discussion, including any additional
   knowledge, examples, or documentation.
6. Submit the final response, review it, then select **Confirm and end
   session**. The app saves the notes and runs its normal topic coverage check.
   If you are not ready to finish, select **Continue interview** instead.
7. To cover another subject, start another open-topic interview with the same
   person. They can choose a new subject or revisit one from an earlier session.

To discard an interview started by mistake, open **Cancel interview** before
recording the first response, confirm the warning, and select **Cancel and
discard interview**. This removes the session and any topics or unsaved notes
created only by that session. It does not remove notes already saved by
completed sessions. The cancel option disappears after the first response.

Captured topics appear in the sidebar, and completed and saved sessions appear
under **Interview history**. Session notes remain associated with the person
and topic, so different people can discuss similarly named topics without
sharing their notes.

### Type or dictate interview answers

The interviewer's questions and responses appear in the central conversation
panel, which scrolls to the newest message. Type in the bottom composer and
press **Enter** to send; use **Shift+Enter** for a new line. Or select
**Dictate**, speak, and select **Send**. Dictation uses your browser's speech
service, which may process audio; do not dictate sensitive information.

## Review notes

Review, publishing, and export options are hidden until you unlock
**Administration** with the admin password. Unlocking is per browser session;
select **Lock Admin** to hide these options again.

1. Open **Review notes**.
2. Review each note and its supporting quote.
3. Mark notes as **confirmed**, **pending**, or **rejected**, and edit or remove
   content as appropriate.
4. Select **Save review**.

Only confirmed notes are published by default. Rejected notes remain in the
review history but are excluded from publishing and export. To reject or
permanently delete several notes at once, open **Reject or delete selected
notes**, select them, and choose the appropriate action. Permanent deletion
requires an explicit confirmation checkbox.

Review notes for accuracy and appropriateness before sharing them.

## Publish knowledge

The home-page **artifacts waiting for verification and publishing** button
counts notes that are not rejected and have not been successfully indexed by a
publish operation. Select it to open the queue, grouped by person and topic.
Items with pending notes open **Review notes**; confirm or edit them and save
the review before publishing. Items with only confirmed notes open **Publish to
Matcha** directly. This is a manual workflow, not an automatic publishing
queue. New and edited notes remain local until a reviewer publishes them.

1. Open **Publish to Matcha**.
2. Choose a target Mission where you have edit rights.
3. Leave **Also publish notes still marked pending** unchecked unless you
   specifically intend to include unreviewed notes.
4. Review the notes and confirm they contain no PHI/PII or credentials by
   selecting the confirmation checkbox.
5. Select **Publish** and check the results and any indexing warnings.

Publishing updates the files for the person's knowledge base in the selected
Mission. Use a test Mission first and get the appropriate owner's approval
before publishing to production.

## Export notes

Open **Export** to preview and download the person's pending and confirmed
notes as a Markdown knowledge file. Rejected notes are excluded. This creates
a local download only; it does not upload or publish the file to Matcha. The
Markdown uses the same topic structure and format as the files published to
Matcha.

## Find answers

From the home page, choose **Find Answers** to query knowledge bases that have
been published to Matcha. Ask follow-up questions in the same conversation;
recent turns are sent as context so the search can understand references, but
answers must still be supported by sources in the selected published knowledge.
If the request is ambiguous, Find Answers may ask one clarifying question.
Responses are formatted with headings and lists, and expandable citations
scroll within the conversation panel while the question box stays in place.
While a search is running, a spinner displays a rotating status message.
The **Topics on file** banner shows published topics in the selected search
scope as ideas for questions. Check the returned sources and note-review
status. After an answer, mark it helpful or not helpful; a downvote can include
an optional reason. Admin's **Find Answers feedback** tab summarizes votes by
source file to help prioritize human review. Votes do not automatically change
search rankings or model behavior.

## Admin: delete local test profiles

Set a strong `LEGACY_KEEPER_ADMIN_PASSWORD` value in the private `.env` file
and restart the app. Choose **Administration** in the left sidebar and enter that
password.

In **Manage local data**, select a local profile, type **DELETE**, then choose
**Delete local profile and interview data**. This permanently deletes that
profile's local profile, notes, and interview sessions. Back up
`interview_data` first if you may need the records later.

In **Usage report**, review saved interviews by profile, with start and end
date/time, status, recorded active duration, and note count. Paused time is
excluded. Active time stops at the last saved activity checkpoint; older
sessions without tracked active time show a blank duration. Times use the
server's local timezone. You can download the rows as a CSV. The report does
not include transcripts or identify the staff operator; the app has no
individual staff accounts. It reads the local session files, so deleting a
profile also removes its interview history from future reports. This is a
usage summary, not a tamper-resistant audit log.

In **Find Answers feedback**, review helpful/not-helpful totals, downvote
reasons, recent votes, and source files associated with feedback. Use these as
signals for human review; individual votes do not automatically alter
retrieval or published knowledge.

This does not delete anything already published to Matcha, and it does not
remove the Find Answers Q&A logs. Manage published content separately in
Matcha. The Admin password gates this page and the review, publishing, export,
and publication-queue options. It is not a replacement for organizational
sign-in or network access controls.

## Pilot deployment on a Windows server

The current app is a Streamlit application. Run it with Streamlit; Waitress is
a WSGI server and cannot directly host this app. If Waitress becomes a
requirement, the app will need to be migrated to a WSGI-compatible framework.

For an initial group of users, deploy a controlled pilot:

1. **Prepare the server.** Use a supported Windows Server machine and a
   dedicated folder for the application. Install a supported Python version
   and the exact application dependencies in a virtual environment. Record the
   Python version and dependency versions so the deployment can be reproduced.
2. **Configure secrets.** Provide the required MatchaOS settings through a
   protected environment configuration. Restrict access to the configuration
   and never place real API keys in source control, screenshots, logs, or this
   guide. Rotate any key that may have been exposed.
3. **Choose durable data storage.** The app currently stores interview
   profiles, sessions, and notes as JSON files in `interview_data` relative to
   its working directory. Ensure the service account can write there, back up
   the folder, and preserve it across application updates. Do not have separate
   server instances write to the same data folder; this file-based storage is
   not designed for concurrent multi-instance use.
4. **Run under a Windows service account.** Use a dedicated, non-administrator
   account with only the required folder and network permissions. Set the
   service working directory to the project folder so relative data paths
   resolve consistently. Use a Windows service wrapper such as WinSW or NSSM
   to run:

   ```powershell
   .\.venv\Scripts\python.exe -m streamlit run .\interviewer_matcha.py --server.headless true --server.address 127.0.0.1 --server.port 8501
   ```

   Configure the wrapper to start on boot, restart after unexpected exits, and
   write standard output and errors to access-controlled log files. Test the
   service while logged off; an interactive terminal run is not a substitute
   for verifying the Windows service.
5. **Add controlled network access.** For users on the server itself, open
   `http://127.0.0.1:8501`. For other users, put an approved HTTPS reverse
   proxy (for example, IIS configured for reverse proxy and WebSockets) in
   front of Streamlit. Keep Streamlit bound to `127.0.0.1`; do not expose port
   8501 directly to the network. Require organizational authentication and
   restrict access to the intended pilot group.
6. **Test with non-sensitive sample data.** Verify network and Admin password
   access controls,
   interview creation, topic changes, note review, publishing to a test Mission,
   backups, and service restart behavior before inviting users. The current app
   does not provide user authentication or per-user authorization itself, so
   do not treat network placement alone as sufficient protection for sensitive
   or production use.

### Updating the pilot during active development

1. Announce a maintenance window and stop the Windows service before updating.
2. Back up `interview_data`, the protected configuration, and the currently
   deployed application version. Keep secrets out of the application backup
   if it is stored somewhere with broader access.
3. Deploy a reviewed, known version of the code and its dependencies. Avoid
   editing the running server's files directly; keep a copy of the last known
   working version so you can roll back.
4. Start the service and verify its logs and health in a browser. Test the
   changed workflow with non-sensitive data.
5. If validation fails, stop the service, restore the previous application
   version, and restart it. Restore data only if it was changed incompatibly;
   preserve a copy of current data before any restore.

For a small pilot, use one application instance with scheduled backups. Before
expanding access, assess authentication, authorization, privacy, audit logging,
data retention, backup recovery, and concurrent access. Consider moving
profiles and notes to a database before running multiple workers or instances.

## Privacy and troubleshooting

- Do not enter patient names, sensitive personal information, or credentials.
- Interview answers are sent to the configured MatchaOS API for processing.
  Notes are stored locally and are uploaded only when you publish.
- Browser dictation uses the browser's speech service, which may process audio.
  Avoid dictating sensitive information.
- If an interview answer fails to process, the app asks you to resend it.
- If coverage checking fails after a session, the session and notes are saved;
  you can retry the coverage check.

## Keeping this guide current

This guide reflects the current Streamlit interface. When workflows, labels, or
data handling change, update the relevant steps here along with the app change.
