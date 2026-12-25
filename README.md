# Document handoff rehearsal

Rehearse a restricted folder upload, read back the result, and verify a portable backup against a trusted source. The destination is an ordinary **local directory**. The program uses the Python standard library and synthetic documents. It has no cloud client, login, sharing operation or network request. [中文快速上手](README.zh-CN.md)

## Try it

Use Python 3.10+ in the project directory. Create an empty local destination once.

```sh
mkdir runs
python handoff.py publish examples runs sample
python handoff.py verify examples runs sample
python -m unittest -v
```

Open `runs/sample/index.html` in a browser to read the index. The first command that processes the batch reports `published`. Subsequent matching operations report `verified`. The word “publish” here means creating a local copy. It does not share a link or change anyone's access.

The example contains three fictional documents across two sections. Two documents reference the same weekly table. Expect two attachment references, one distinct attachment file, and one document in each review category. The test suite also checks altered source content, changed archive bytes, unexpected destination files, path traversal, hard links, invalid labels and HTML escaping.

## What goes into a batch

Use a private source directory containing `batch.json` and only the files you intend to hand off. See [the sample manifest](examples/batch.json) for a complete example.

```json
{
  "documents": [
    {
      "file": "rain.txt",
      "title": "Rain gauge notes",
      "section": "Garden",
      "review": "confirmed",
      "attachments": ["weekly.csv"]
    }
  ]
}
```

Each document has one unique TXT file, a title, a section, a declared review status and zero to ten distinct CSV attachment names. Different documents may refer to the same attachment. Review labels are `confirmed`, `pending` and `ambiguous`. Counts summarize labels supplied by the manifest author. They do not score content or infer whether an assertion is true.

Use lowercase ASCII basenames starting with a letter, followed by letters, digits, underscores or hyphens. The maximum stem length is 63 characters. Use the same rules for the batch label. The tool does not accept nested paths, reserved device names or multiple extensions. Files must be nonempty UTF-8 text. Only manifest-referenced files are copied. Additional files in the source are ignored.

The manifest is limited to 128 KiB and 100 documents. The total source payload, including the manifest, is limited to 8 MiB. The reader and ZIP builder operate in memory. CSV contents are copied without interpretation. Use trusted inputs and inspect any spreadsheet formulas before opening CSV files in an application.

## Handoff and verification

1. Select a private, pre-existing local destination with a separate source directory. The two trees must be disjoint. The operator controls the approved directory argument. A manifest cannot change it.
2. `publish` prepares the payload in a temporary subdirectory of that destination, checks the staged bytes, renames the completed folder into place and reads it back. An existing batch is verified in place. Changes under the same label cause a failure. Use a fresh label for a revision.
3. `verify` reconstructs the expected package from the trusted source. It checks exact filenames and file bytes, compares the deterministic backup ZIP and checks its members individually without extracting them. A changed receipt, missing file, surplus member or mismatched backup fails the operation. A matching result exits with code 0. Input and verification errors exit with code 2.

| Destination member | Purpose |
| --- | --- |
| `index.html` | Offline, section-based reader with relative document and attachment links |
| `files/` | Documents and distinct attachments |
| `batch.json` | Original review labels and references |
| `backup.zip` | Uncompressed copy of the index, manifest and referenced files |
| `receipt.json` | Review and attachment counts, byte lengths and SHA-256 digests, including the backup |

The receipt stays outside the archive so it can describe the completed ZIP. Preserve the original source and an independent trusted copy of the receipt. A ZIP beside its originals does not protect against losing the whole disk. For recovery practice, restore a verified archive to a separate location and check its index, document coverage and attachment links.

## Scope and limits

Use a trusted, stable local filesystem with one writer at a time. The code rejects links and reparse points at inspected locations, including multiply linked input files. It is not a sandbox for hostile filesystem changes. Do not use a network share, a live synchronization directory or paths controlled by other users. A forced interruption can leave a temporary staging folder.

Directory selection simulates an approved scope. It cannot prove external service permissions, parent-folder visibility, ownership or sharing settings. There is no encryption, signing, retention policy, remote upload, spreadsheet synchronization or automatic cleanup of completed batches. The package includes readable content and review metadata. Keep it private. Exact ZIP comparison assumes the same package format and compatible Python ZIP serialization.

## Related work

[Project directory and development notes](https://github.com/ethanShen1017/engineering-projects) · [MIT license](LICENSE)
