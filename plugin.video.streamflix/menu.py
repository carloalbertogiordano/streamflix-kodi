"""StreamFlix's own list of choices, in place of Kodi's dialogs."""
import xbmcgui

import backend

LIST = 10


class Menu(xbmcgui.WindowXMLDialog):
    def choose(self, heading, options, current, position):
        self.heading, self.options, self.current, self.position = heading, options, current, position
        self.picked = -1
        self.doModal()
        return self.picked

    def onInit(self):
        self.setProperty("heading", self.heading)
        items = []
        for index, option in enumerate(self.options):
            item = xbmcgui.ListItem(*((option,) if isinstance(option, str) else option), offscreen=True)
            item.select(index == self.current)
            items.append(item)
        control = self.getControl(LIST)
        control.reset()
        control.addItems(items)
        control.selectItem(max(self.position, 0))
        self.setFocusId(LIST)

    def onClick(self, id):
        self.picked = self.getControl(LIST).getSelectedPosition()
        self.close()


def select(heading, options, current=-1, position=None):
    """The index picked, or -1. An option is a text, or a text and its value. `current` gets a mark."""
    if not options:
        return -1
    menu = Menu("streamflix-menu.xml", backend.PATH, "Default", "1080i")
    return menu.choose(heading, options, current, current if position is None else position)
