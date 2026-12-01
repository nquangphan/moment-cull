"""10,000 metadata records backed by hard links to a permitted real fixture."""
import os
import sys
from pathlib import Path

from engine.catalog import Catalog
from engine.metadata import identity
from engine.moments import Moments

data, root = map(lambda p: Path(p).resolve(), sys.argv[1:])
source=root/"portrait-01.jpg"
catalog=Catalog(data)
session=catalog.create_session(str(root),"10,000-photo performance fixture")["id"]
file_stats=identity(source,root)


def rows():
    for i in range(10000):
        name=f"gallery-{i:05}.jpg"
        target=root/name
        os.link(source,target)
        start=1_760_150_401_000_000+i*4_000_000
        yield (f"gallery-{i:05}",session,str(target),name,file_stats["device"],
               file_stats["inode"],file_stats["size"],file_stats["mtime"],start)


with catalog.write() as db:
    db.executemany("""INSERT INTO photos(id,session_id,path,filename,device,inode,size,mtime,capture_time,
      domain, decode_status,availability,width,height,orientation,timestamp_source)
      VALUES(?,?,?,?,?,?,?,?,?,'utc','ready','present',512,512,1,'DateTimeOriginal')""",rows())
Moments(catalog).rebuild(session)
