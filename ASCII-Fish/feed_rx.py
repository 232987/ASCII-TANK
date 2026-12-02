import network
import espnow
import config


class FeedReceiver:
    def __init__(self):
        sta = network.WLAN(network.STA_IF)
        sta.active(True)
        self.e = espnow.ESPNow()
        self.e.active(True)
        self.key = config.FEED_KEY
        self.n = len(self.key)
        self.last = -1

    def poll(self):
        fed = False
        while self.e.any():
            mac, msg = self.e.irecv(0)
            if msg is None:
                break
            if len(msg) == self.n + 1 and msg[:self.n] == self.key:
                seq = msg[self.n]
                if seq != self.last:
                    self.last = seq
                    fed = True
        return fed
