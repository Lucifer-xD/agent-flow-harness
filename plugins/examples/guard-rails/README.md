# Guard rails

Stops the agent before it runs a command that is hard to undo:

- deleting a whole disk or your home folder
- force-pushing with git
- dropping a database

When it stops one, the agent is told why and can find another way. You can add your own patterns in the plugin's settings.
