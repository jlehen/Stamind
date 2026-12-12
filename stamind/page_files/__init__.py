"""The pages' files: the calendar and "Goals & plan" read their data from encrypted files in a
Google Cloud Storage bucket (DESIGN_miniapp_storage.md). `recipe` holds the key, names and
encryption (§5), `bucket` the four requests to Google (§12), `sync` the step after every command
(§6) and what `sm data publish` and `sm data unpublish` run (§9).
"""
