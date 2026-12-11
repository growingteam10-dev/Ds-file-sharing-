
import asyncio
import uvloop

from helper.runner import Bot, runner

async def main():
    task = asyncio.create_task(runner())
    try:
        await Bot.start()
        from pyrogram import idle
        await idle()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await Bot.stop()

if __name__ == "__main__":
    uvloop.run(main())
