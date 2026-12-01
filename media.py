"""Target only Windows media sessions which were playing, never send a blind toggle."""
import asyncio
from concurrent.futures import ThreadPoolExecutor

class MediaWorker:
    def __init__(self):
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='media')
        self.held=[]
    def pause(self): return self.pool.submit(lambda:asyncio.run(self._pause()))
    def resume(self): return self.pool.submit(lambda:asyncio.run(self._resume()))
    async def _pause(self):
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager, GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status
        manager=await asyncio.wait_for(Manager.request_async(),2)
        # Only the current Windows media session, matching keyboard media controls.
        session=manager.get_current_session()
        if session is None: return 0
        info=session.get_playback_info()
        if info is None or info.playback_status!=Status.PLAYING: return 0
        if info.controls and not info.controls.is_pause_enabled: return 0
        if await asyncio.wait_for(session.try_pause_async(),3):
            self.held.append(session); return 1
        return 0
    async def _resume(self):
        if not self.held: return 0
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status
        held,self.held=self.held,[]
        failed=0
        for session in held:
            try:
                info=session.get_playback_info()
                if info and info.playback_status==Status.PAUSED:
                    if not await asyncio.wait_for(session.try_play_async(),3): failed+=1
            except Exception: failed+=1
        return failed
    def shutdown(self):
        # Queue behind any pending pause so a normal exit cannot leave a session held.
        try: self.resume().result(timeout=10)
        except Exception: pass
        self.pool.shutdown(wait=False)
