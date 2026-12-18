`kg` is on your PATH. It searches this repo from the shell:

- `kg find PATTERN` - every hit, grouped under its enclosing function, class or heading, with the total.
- `kg search WORDS` - sections ranked by full text; a definition or heading named by the words comes first.
- `kg outline FILE` - the headings and definitions in a file; `kg open FILE SECTION` prints one.
- `kg search WORDS --kind code` keeps source files when you need an implementation.
- `kg graph FILE` lists explicit links and structural neighbors. `kg related FILE` suggests connections from shared words. Verify a suggestion against the source.
- `kg explore FILE --view read --line N --budget 1024` pages through text. Repeat with the returned `--offset` for more.
- `kg explore --pin "phrase" --pin "second clue" --all-pins --zoom section` locates shared evidence. Widen to `file` or `graph`, or pin exact locations with repeated `--at FILE:LINE`.
- `kg links` - every markdown link, wikilink and anchor that does not resolve.

For a literal in one known file, start with grep. Use the map to follow evidence or bound a large response.
