#!/bin/bash
# runit starts this with no HOME, and the UI's manual start runs a job as a
# child of it. makemkvcon finds its registration key through $HOME/.MakeMKV,
# so without this a manually started job runs MakeMKV unregistered, which an
# expired version refuses: "This application version is too old".
export HOME=/root
echo "Starting web ui"
chmod +x /opt/arm/arm/runui.py
exec /bin/python3 /opt/arm/arm/runui.py
