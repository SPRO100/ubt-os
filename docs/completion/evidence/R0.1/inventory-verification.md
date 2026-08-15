# Dashboard V4 source-package verification

Verification date: 2026-07-29

Operator: Codex local repository operator

Source: owner-supplied
`C:\Users\user\Desktop\UBT-OS-Codex-Package-v4.0.zip`

The source path is local provenance only; the ZIP and images are not committed.
The verification read bytes directly from the ZIP using .NET
`System.IO.Compression`, calculated SHA-256 with
`System.Security.Cryptography.SHA256`, and decoded dimensions with
`System.Drawing.Image`.

| Package member | Bytes | SHA-256 | Type | Dimensions |
|---|---:|---|---|---:|
| `exec-a8788c18-f18e-4e40-999c-10c620240a2e.png` | 1,711,584 | `41a7e9e53501e0c2f041af5cd0110e53c79685b3726c2093d0487b170b043078` | PNG (`image/png`) | 1568 × 1003 |
| `73C3EA12-131D-435E-AFC8-22A9AE08EB2B.jpeg` | 168,299 | `e7a32298a961387f3cd2bb51a11e1886b284a063aa1518dbad7fd9c9667e83fa` | JPEG (`image/jpeg`) | 1024 × 1536 |

Package SHA-256:
`76e1f8a434168db244ad4c8f767f3cd216ce0a21685ca84269c442b5c16d9be3`.

Result: both member hashes, byte sizes, MIME formats and dimensions match
`docs/design/dashboard-v4-reference-inventory.json`.

This proves inventory integrity only. It does not approve either image,
authorize Dashboard implementation or constitute runtime evidence.
