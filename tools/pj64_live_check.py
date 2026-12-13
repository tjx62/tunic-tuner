#!/usr/bin/env python3
"""Test only: talk to a real Project64 4.x from WSL or Windows, for the live checklist.

  python3 tools/pj64_live_check.py serve              # keep running; tools/pj64_live_driver.js connects to it
  python3 tools/pj64_live_check.py info               # loaded ROM: id, country, version
  python3 tools/pj64_live_check.py peek 800f8128 9    # tunic bytes (kokiri, goron, zora)
  python3 tools/pj64_live_check.py poke 800f8128 1e691b
  python3 tools/pj64_live_check.py pad 1000 6         # hold buttons (hex: 8000 = A, 1000 = Start) for 6 reads

Setup: copy tools/pj64_live_driver.js and mods/project64/tunic-bridge.js into Project64's Scripts folder, enable
the debugger, and run both scripts. Windows, menus and screenshots are in tools/pj64_live_check.ps1.
"""
import itertools
import socket
import sys
import threading

DRIVER_PORT = 8816    # tools/pj64_live_driver.js connects here
COMMAND_PORT = 8817   # the commands above (UDP)


def serve():
    driver = [None]
    answers = {}
    arrived = threading.Condition()

    def read(conn):
        for line in conn.makefile('r', encoding='utf-8', newline='\n'):
            number, _, answer = line.rstrip('\n').partition(' ')
            with arrived:
                answers[number] = answer
                arrived.notify_all()

    def accept(server):
        while True:
            driver[0] = server.accept()[0]
            print('driver connected', flush=True)
            threading.Thread(target=read, args=(driver[0],), daemon=True).start()

    server = socket.create_server(('127.0.0.1', DRIVER_PORT))
    threading.Thread(target=accept, args=(server,), daemon=True).start()
    commands = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    commands.bind(('127.0.0.1', COMMAND_PORT))
    for number in map(str, itertools.count(1)):
        command, sender = commands.recvfrom(65536)
        try:
            driver[0].sendall(('%s %s\n' % (number, command.decode())).encode())
        except (AttributeError, OSError):
            commands.sendto(b'no driver', sender)
            continue
        with arrived:
            arrived.wait_for(lambda: number in answers, timeout=3)
            commands.sendto(answers.pop(number, 'timeout').encode(), sender)


def send(command):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(5)
        s.sendto(command.encode(), ('127.0.0.1', COMMAND_PORT))
        return s.recv(65536).decode()


if __name__ == '__main__':
    if sys.argv[1:] == ['serve']:
        serve()
    elif sys.argv[1:]:
        print(send(' '.join(sys.argv[1:])))
    else:
        print(__doc__)
