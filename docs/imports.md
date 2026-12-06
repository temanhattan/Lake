# Import formats

Lake accepts ChatGPT `conversations.json`, Claude JSON exports, Markdown, text, and pasted transcripts. Use **Import chats** in the library or run `python -m lake import-folder PATH` to import every supported file under a folder.

Markdown and text imports split `User:` and `Assistant:` labels into messages; unmarked text stays together as one message. JSON imports are parsed by source-specific modules under `lake/parsers/`. Re-importing identical content is skipped; changed content updates the existing chat.

Imports are bounded to 50 MB per file, 100,000 messages per conversation, 2 MB per text field, and 80 JSON nesting levels. ZIP exports may contain up to 100 entries and 50 MB total uncompressed content, with a maximum 100:1 compression ratio; absolute paths and traversal entries are rejected. Invalid Unicode controls and lone surrogates are reported per conversation where parsing can continue. Each valid conversation is written in its own SQLite transaction, so a failed conversation does not leave partial rows or prevent neighboring conversations from importing.

The [manual sample](../demo/manual/transcript.md) is fictional and safe to use for a first import.
