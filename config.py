import os

# Grab these from Railway's environment variables
BOT_TOKEN = os.getenv("BOT_TOKEN", "8577869541:AAEyjWBVsOei8EQAyIaSakRHqOwrhvGMieI") # Fallback to empty string to prevent InvalidToken errors
ADMIN_GROUP_ID = int(os.getenv("ADMIN_GROUP_ID", "-1005904399933"))

if not BOT_TOKEN or not ADMIN_GROUP_ID:
    print("♦️ OOPSIE PUDDIN'! You missed a spot! ♦️")
    print("Check your Railway 'Variables' tab and make sure BOT_TOKEN and ADMIN_GROUP_ID are there!")
