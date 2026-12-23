"""Open and close the sheets and popovers holding Identify's controls, through their openers."""


def reveal(page, sel):
    """Open the sheet or popover holding sel through its visible opener, so sel can be clicked."""
    opener = page.evaluate(
        """s => { const h = document.querySelector(s).closest('dialog,[popover]');
        if (!h || h.matches('[open],:popover-open')) return null;
        return `[aria-controls="${h.id}"],[popovertarget="${h.id}"]`; }""",
        sel,
    )
    if opener:
        page.locator(opener).first.click()
    page.locator(sel).first.wait_for()


def filters(page, k):
    """A phone's filter sheet on section k (0 What, 1 When, 2 Where, 3 Who): two taps."""
    page.tap(".cat.more")
    page.wait_for_selector("body[data-pool] #bsheet[open]")
    page.tap(f"#ah{k}")


def close(page):
    """Close an open sheet, since a modal makes the cards inert."""
    page.keyboard.press("Escape")
    page.wait_for_function("!document.querySelector('dialog[open]')")
