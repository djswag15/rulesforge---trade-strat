# Encoding Cleanup

The executive summary was inspected and its mojibake-encoded Unicode sequences should be corrected in UTF-8 source encoding before final report expansion.

Known sequence examples:
- `â€”` should be `—`
- `â€“` should be `–`
- `âˆ’` should be `−`
- `Ã—` should be `×`
- `â€˜` / `â€™` should be `‘` / `’`
