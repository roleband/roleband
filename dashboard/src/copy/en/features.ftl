## The Features page (features/menu/FeaturesScreen.tsx): every place the side bar can list, each with a switch

# kind=sentence note="Under the page title; a place taken off the menu still opens from this page and from the command palette; $platform is mac or other, for the keys that open it"
features-intro = Choose what the menu lists. A place off the menu still opens from here and with { $platform ->
    [mac] ⌘K
   *[other] Ctrl K
}.
# kind=sentence note="Under the page title while the menu is being arranged; the arrows are the keys that move a focused entry"
features-arrange-intro = Drag an icon in the menu to move it, or focus it and press ↑ or ↓.
# kind=button note="Opens the mode in which the side bar's entries can be moved"
features-arrange = Arrange menu
# kind=button note="Closes the mode in which the side bar's entries can be moved"
features-arrange-done = Done

# kind=label note="A group of places: the ones used every day"
features-section-work = Daily work
# kind=label note="A group of places: reading the market and the employers"
features-section-research = Research
# kind=label note="A group of places: keeping the radar tidy and up to date"
features-section-upkeep = Upkeep
# kind=label note="A group of places: the person's own settings and the app's"
features-section-you = You and the app

# kind=sentence note="What the Radar gives; the first sentence is the outcome, the second what is inside"
features-about-radar = Every open role at the companies you follow, ranked by how well it fits you. Pay, level and place are on every row, estimated when the posting does not say.
# kind=sentence note="What Top picks gives: the person's own AI assistant does the reading"
features-about-top-picks = Your AI assistant learns what you want, reads every new role, and keeps the few worth a move. Each pick arrives with the reasons it was chosen.
# kind=sentence note="What the Pipeline gives"
features-about-pipeline = Every application in one place, from the first save to the final answer. See where each one stands, your next step and the interviews ahead.
# kind=sentence note="What Insights gives"
features-about-insights = Read the market before you move. See who is hiring now, what each level pays and which skills are in demand.
# kind=sentence note="What Companies gives"
features-about-companies = Know an employer before you apply. Each company shows its open roles, its comp bands and what its levels really mean.
# kind=sentence note="What Duplicates gives: postings the person marks as the same role stack into one row on the Radar"
features-about-duplicates = A company often posts one role twice: in several cities, or again after a while. Decide which postings are the same role, and they stack on your Radar.
# kind=sentence note="What Notifications gives"
features-about-notifications = Everything since your last visit, in one list: new roles, finished scans and saved roles that closed. The bell in the top bar opens the same list.
# kind=sentence note="What Profile gives"
features-about-profile = Set your track, seniority, places and minimum base, and the Radar ranks every role against them. Your experience lives here too.
# kind=sentence note="What Settings gives"
features-about-settings = Choose the companies to follow and when scans run. Set up AI, plugins, language and your data.
# kind=sentence note="What the light and dark switch in the side bar gives"
features-about-theme = Switch between the light and the dark theme in one click, from any screen.

# kind=link note="Opens the place a row describes"
features-open = Open
# kind=aria note="The Open link's full name: Open Radar"
features-open-place = Open { $name }
# kind=aria note="The switch that lists or unlists a place in the side bar: Radar in the menu"
features-in-menu = { $name } in the menu
# kind=status note="A small tag beside the name of a feature an update added, until the person opens or switches it"
features-new = New
# kind=aria note="The control on the light and dark row that picks the theme"
features-theme = Theme
# kind=button
features-theme-light = Light
# kind=button
features-theme-dark = Dark

# kind=link note="Puts back the menu of a new install: which places are listed, and their order"
features-restore = Restore the default menu
# kind=toast note="After the default menu is restored; offered with Undo"
features-restored = The default menu is back.
# kind=error
features-save-failed = Couldn't save that change. Try again.
