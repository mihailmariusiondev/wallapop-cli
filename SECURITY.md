# Security policy

Report a vulnerability privately through the repository's security advisory form ("Report a vulnerability"), not in a public issue.

- Never paste cookies, session tokens, bearer tokens, passwords, card or bank data, or full `doctor`/error output that you have not read, in an issue or pull request. The CLI redacts known secret fields, but check before you share.
- Include the CLI version (`wallapop --version`), the command line with IDs replaced, and the envelope's `outcome`, `exit_code` and `error.code`.
- The tool talks to Wallapop's private web API on your own account. Problems in Wallapop itself go to Wallapop.
