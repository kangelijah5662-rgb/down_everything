"""Offline tests. Never make a request to any repository or listed attachment."""
from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

import httpx
import catalog_engine as catalogs


GH = "https://github.com/owner/demo"
HF = "https://huggingface.co/owner/demo"
ZEN = "https://zenodo.org/records/123456"
IA = "https://archive.org/details/film"
SHA = "abcdef0123"*4
FILE_SHA256 = "0123456789AbCdEf"*4


def release(name="demo.zip", **updates):
    entry = dict(name=name,size=123,state="uploaded",
                 browser_download_url=GH+"/releases/download/v2/"+name)
    entry.update(updates)
    return entry


def scan(url, payload):
    with patch.object(catalogs,"_get",return_value=payload):
        return catalogs.scan(url)


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.stream = self.enterContext(patch("catalog_engine.httpx.stream",
                                            side_effect=AssertionError("No network in tests")))

    def test_scope(self):
        for url in (GH,GH+"/releases",GH+"/releases/latest/",GH+"/releases/tag/v1.1",
                    ZEN,IA,HF,HF+"/tree/main/models",HF.replace(".co/",".co/datasets/")):
            self.assertTrue(catalogs.match(url),url)
        for url in (None,42,"",GH+"/issues",GH+"/pull/7",GH+"/blob/main/file.pdf",
                    GH+"/releases/download/v1/a.zip",GH+"/releases/tag/%2e%2e/test",
                    GH+"/releases/tag/%2F..%2Fbad",GH+"/releases/tag/%FF",GH+"/tree/main",
                    GH.replace("github.com","user@github.com"),GH.replace("https:","http:"),
                    GH.replace("github.com","github.com:443"),GH.replace("github.com","github.com.evil"),
                    "https://127.0.0.1/owner/demo",HF+"/resolve/main/file.mp3",HF+"/blob/main/file.txt",
                    HF+"/tree/main/a/%252e%252e",HF.replace(".co/",".co/docs/"),ZEN+"/files/test.pdf",
                    IA+"/folder/file.mp4",IA+"/../private",IA+"\\secret",IA+"\n"):
            self.assertFalse(catalogs.match(url),url)
            self.assertEqual(catalogs.scan(url),[])

    def test_github_release_and_sources(self):
        entry=release("文档 1.pdf",browser_download_url=GH+"/releases/download/v2/%E6%96%87%E6%A1%A3%201.pdf")
        data=dict(tag_name="v2",draft=False,assets=[entry,entry,release(state="open"),release(private=True),
                    release("../outside.zip"),release(browser_download_url="http://127.0.0.1/file.zip"),
                    release(browser_download_url=GH+"/releases/download/v2/demo.zip?secret=yes")])
        with patch.object(catalogs,"_get",return_value=data) as get:
            rows=catalogs.scan(GH+"/releases/tag/v2?token=ignored#section")
            get.assert_called_once_with("https://api.github.com/repos/owner/demo/releases/tags/v2")
        self.assertEqual([r["name"] for r in rows],["文档 1.pdf","demo-v2.zip","demo-v2.tar.gz"])
        self.assertEqual(rows[0]["url"],entry["browser_download_url"])
        self.assertEqual((rows[0]["size"],rows[0]["kind"]),(123,"document"))
        self.assertEqual(rows[1]["url"],GH+"/archive/refs/tags/v2.zip")
        self.assertEqual(len(scan(GH.replace("owner","Owner"),data)),3)
        self.assertTrue(all(set(r)=={"url","name","kind","label","size"} for r in rows))
        self.assertEqual(scan(GH+"/releases/tag/v1",data),[])
        self.assertEqual(scan(GH,{**data,"draft":True}),[])
        self.assertEqual(scan(GH,{**data,"tag_name":"../../x"}),[])

    def test_github_exact_sha256_only_on_named_asset(self):
        invalid = (None,{},123,FILE_SHA256,"unknown:"+FILE_SHA256,
                   "sha256:"+FILE_SHA256[:-1],"sha256:"+FILE_SHA256+"\n",
                   "sha256:"+FILE_SHA256+"1","sha256:"+"z"*64)
        assets = [release(digest="sha256:"+FILE_SHA256)]
        assets.extend(release(f"other{i}.zip",digest=v) for i,v in enumerate(invalid))
        rows=scan(GH,dict(tag_name="v2",draft=False,assets=assets))
        self.assertEqual(len(rows),len(assets)+2)
        self.assertEqual(rows[0]["sha256"],FILE_SHA256.lower())
        self.assertTrue(all("sha256" not in r for r in rows[1:]))

    def test_lfs_file_hash_never_taken_from_repository_or_blob_id(self):
        parts=[{"sha256":FILE_SHA256},{"oid":FILE_SHA256},{"sha256":FILE_SHA256[:-1]},
               {"sha256":"sha256:"+FILE_SHA256},None]
        info=dict(id="owner/demo",sha=SHA,private=False,gated=False,siblings=[
            dict(rfilename=f"file{i}.bin",lfs=lfs,blobId=FILE_SHA256) for i,lfs in enumerate(parts)])
        rows=scan(HF,info)
        self.assertEqual(len(rows),len(parts))
        self.assertEqual(rows[0]["sha256"],FILE_SHA256.lower())
        self.assertTrue(all("sha256" not in r for r in rows[1:]))

    def test_other_catalogs_declared_file_sha256_only(self):
        info=dict(id=123456,metadata={"access_right":"open"},files=[
            dict(key="a.pdf",checksum="SHA256:"+FILE_SHA256),
            dict(key="b.pdf",checksum=FILE_SHA256)])
        archive=dict(metadata={"identifier":"film"},files=[
            dict(name="a.mp4",source="original",sha256=FILE_SHA256),
            dict(name="b.mp4",source="original",sha256=" "+FILE_SHA256)])
        for rows in (scan(ZEN,info),scan(IA,archive)):
            self.assertEqual(rows[0]["sha256"],FILE_SHA256.lower())
            self.assertNotIn("sha256",rows[1])

    def test_fallback_only_when_missing_latest_on_repository_home(self):
        repo=dict(private=False,full_name="owner/demo",default_branch="feature/demo",size=120)
        with patch.object(catalogs,"_get",side_effect=[None,repo]) as get:
            rows=catalogs.scan(GH)
            self.assertEqual(get.call_count,2)
            self.assertEqual(rows[0]["url"],GH+"/archive/refs/heads/feature/demo.zip")
            self.assertEqual(rows[0]["name"],"demo-feature-demo.zip")
        with patch.object(catalogs,"_get",return_value=None) as get:
            self.assertEqual(catalogs.scan(GH+"/releases/latest"),[])
            self.assertEqual(get.call_count,1)
        for change in (dict(private=True),dict(full_name="other/test"),dict(disabled=True),dict(size=0)):
            with patch.object(catalogs,"_get",side_effect=[None,{**repo,**change}]):
                self.assertEqual(catalogs.scan(GH),[])

    def test_result_limit_preserves_archives(self):
        entries=[release(f"item_{i}.zip") for i in range(500)]
        rows=scan(GH,dict(draft=False,tag_name="v2",assets=entries))
        self.assertEqual(len(rows),catalogs.MAX_ITEMS)
        self.assertEqual(rows[-1]["name"],"demo-v2.tar.gz")

    def test_huggingface_data_subtree(self):
        repo=HF.replace(".co/",".co/datasets/")
        info=dict(id="owner/demo",sha=SHA,private=False,gated=False,
                  siblings=[dict(rfilename="test/track #1.flac",size=123,lfs={"size":7000}),
                            dict(rfilename="test/a/../f.mp4"),dict(rfilename="test/./f.pdf"),
                            dict(rfilename="test2/file.mp4"),dict(rfilename="test/.hidden"),
                            dict(rfilename="test/%2fsecret")])
        with patch.object(catalogs,"_get",return_value=info) as get:
            row,=catalogs.scan(repo+"/tree/v1/test?param=not-shared")
            get.assert_called_once_with("https://huggingface.co/api/datasets/owner/demo/revision/v1?blobs=true")
        self.assertEqual(row["url"],repo+"/resolve/"+SHA+"/test/track%20%231.flac?download=true")
        self.assertEqual((row["kind"],row["name"],row["size"]),("audio","track #1.flac",7000))
        self.assertEqual(len(scan(HF,info)),2)
        for change in (dict(private=True),dict(gated="manual"),dict(gated="auto"),
                       dict(sha="../../else"),dict(id="someone/else"),dict(disabled=True)):
            self.assertEqual(scan(HF,{**info,**change}),[])

    def test_zenodo_record_requires_open_access(self):
        info=dict(id=123456,metadata={"access_right":"open"},
                  files=[dict(key="An example.pdf",size="222",links={"self":"http://localhost/"}),
                         dict(key="../foo.png"),dict(key="dir/a.zip"),dict(key="x.pdf",restricted=True)])
        row,=scan(ZEN,info)
        self.assertEqual((row["kind"],row["size"]),("document",222))
        self.assertEqual(row["url"],"https://zenodo.org/api/records/123456/files/An%20example.pdf/content")
        self.assertEqual(scan(ZEN,{**info,"id":81}),[])
        self.assertEqual(scan(ZEN,{**info,"access":{"files":"restricted"}}),[])
        for policy in ("restricted","closed","embargoed",None):
            self.assertEqual(scan(ZEN,{**info,"metadata":{"access_right":policy}}),[])

    def test_internet_archive(self):
        meta={"identifier":"film","mediatype":"movies"}
        files=[dict(name="movie.mp4",source="derivative",size=9200),
               dict(name="art/poster.jpg",source="original",size="2500"),
               dict(name="private.mp4",source="original",private="true"),
               dict(name="film_files.xml",source="metadata"),dict(name="notes.txt",source="original",size=-1),
               dict(name="film_archive.torrent",source="derivative"),dict(name="../bad.mp3",source="original")]
        data=dict(metadata=meta,files=files)
        rows=scan(IA,data)
        self.assertEqual([r["kind"] for r in rows],["image","document","video"])
        self.assertEqual(rows[0]["url"],"https://archive.org/download/film/art/poster.jpg")
        self.assertEqual(rows[1]["size"],0)
        self.assertEqual(scan(IA,{**data,"is_dark":True}),[])
        for changes in ({"mediatype":"collection"},{"no-download":"1"},{"access-restricted-item":"true"}):
            self.assertEqual(scan(IA,{**data,"metadata":{**meta,**changes}}),[])

    def test_only_fetch_metadata(self):
        @contextmanager
        def fake(method,url,**kw):
            self.assertEqual(method,"GET")
            self.assertFalse(kw["follow_redirects"])
            self.assertFalse(kw["trust_env"])
            self.assertNotIn("Authorization",kw["headers"])
            self.assertNotIn("Cookie",kw["headers"])
            self.assertEqual(url,"https://api.github.com/repos/owner/demo/releases/latest")
            yield httpx.Response(status,headers=headers,stream=httpx.ByteStream(body))
        self.stream.side_effect=fake
        data=json.dumps({"draft":False,"tag_name":"v2","assets":[release()]}).encode()
        normal={"Content-Type":"application/json"}
        for status,headers,body,expected in [
            (200,normal,data,3),(302,{"Location":"https://example.org/"},data,0),
            (403,normal,data,0),(429,normal,data,0),(200,normal,b"bad",0),
            (200,normal,b"x"*(catalogs.MAX_BYTES+1),0),
            (200,{**normal,"Content-Encoding":"gzip"},data,0),
            (200,{"content-type":"text/html"},data,0)]:
            with self.subTest(status=status,headers=headers):
                self.stream.reset_mock()
                self.assertEqual(len(catalogs.scan(GH+"?query=ignored")),expected)
                self.assertEqual(self.stream.call_count,1)

    def test_fail_closed(self):
        for url in (GH,HF,ZEN,IA):
            with patch.object(catalogs,"_get",side_effect=httpx.ReadTimeout("timeout")):
                self.assertEqual(catalogs.scan(url),[])
            for data in (None,{},{"files":[None]}, {"metadata":"not a dict","tag_name":4}):
                self.assertEqual(scan(url,data),[])


if __name__=="__main__":
    unittest.main()
