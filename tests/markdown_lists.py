"""Lists, headings and tables in a reply show as they do in Claude Code, even with no blank line
before them (6 Dec: bullet lists ran together into one sentence in the chat view)."""
import os, sys

assert os.environ["HOME"] == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from switchboard import reader

reply = """Here is where things stand:
- the box reader is fixed
  - tested on a real screen
- the strip says why it waits
1. run the tests
2. release
**Next steps:**
- push
## Heading
text after it
| a | b |
|---|---|
| 1 | 2 |
Some code:
```
- not a list
# not a heading
```
> a quote"""
page = str(reader.render([{"role": "assistant", "text": reply, "ts": "2026-12-06T10:00:00Z"}]))
assert "<li>tested on a real screen</li>" in page, page
body = reader._md().convert(reader.tidy(reply))
for want in ("<p>Here is where things stand:</p>", "<li>the box reader is fixed<ul>",
             "<li>tested on a real screen</li>", "<ol>\n<li>run the tests</li>",
             "<p><strong>Next steps:</strong></p>", "<h2>Heading</h2>", "<p>text after it</p>",
             "<td>2</td>", "<p>Some code:</p>", "<pre><code>- not a list\n# not a heading\n</code></pre>",
             "<blockquote>"):
    assert want in body, (want, body)
assert body.count("<ul>") == 3 and body.count("<table>") == 1, body
# already-tidy text and plain paragraphs are unchanged
plain = "One line\nwrapped line\n\n- a\n- b\n"
assert reader.tidy(plain) == plain, reader.tidy(plain)
assert reader.tidy("```\nx\n```") == "```\nx\n```"
# found by review: deeper lists, longer fences, code inside a list
conv = lambda t: (reader._md().convert(reader.tidy(t)))
deep = conv("- a\n  - b\n    - c\n  - b2\n- a2")
assert deep.count("<ul>") == 3 and "<li>b<ul>\n<li>c</li>" in deep, deep
four = conv("before\n````markdown\n```python\nx = 1\n```\n````\nafter")
assert "```python\nx = 1\n```\n</code></pre>" in four and "<p>after</p>" in four, four
inlist = conv("- run this:\n  ```\n  make\n  ```\n- done")
assert inlist.count("<ul>") == 1 and "<pre><code>make\n</code></pre>\n</li>" in inlist, inlist
once = reader.tidy("- run this:\n  ```\n  make\n\n  make install\n  ```\n- done")
assert reader.tidy(once) == once, "tidy twice changes nothing"
two = reader._md().convert(once)
assert two.count("<pre>") == 1 and "make\n\nmake install" in two, two
code = reader._md().convert(reader.tidy("- step\n\n        x = 1\n"))
assert "<pre><code>x = 1" in code, code
print("ALL PASSED")
