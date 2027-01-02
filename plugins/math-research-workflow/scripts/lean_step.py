"""Read existing author progress and verification records without starting Lean."""
from collections import Counter
import json
from pathlib import Path
import re

from reading_materials import local, manifest_rows
import research_state as state
import verification_note


def progress(Root):
	Pathname = local(Root, "state/lean-progress.json")
	Raw = state.read_optional(Pathname)
	Data = json.loads(Raw) if Raw is not None else {"schema":"lean-progress/v1", "checked":{}}
	if(not isinstance(Data,dict) or Data.get("schema")!="lean-progress/v1" or not isinstance(Data.get("checked"),dict)):
		raise ValueError("invalid state/lean-progress.json")
	return Pathname, Raw, Data


def live_progress(Root, Current):
	"""Read bounded local counters only. Never follow an output path from project data."""
	Run = Current.get("run")
	if(Current.get("status")!="checking" or not isinstance(Run,str) or not re.fullmatch("[0-9a-f]{32}",Run)):
		return None
	try:
		Trace = local(Root,".research-state/verification/"+Run+".log")
		if(not Trace.is_file()):
			return None
		with Trace.open("rb") as Stream:
			Stream.seek(max(0,Trace.stat().st_size-2048))
			Lines = Stream.read(2048).split(b"\n")[:-1]
		for Line in reversed(Lines):
			Match = re.fullmatch(rb"lean-progress/v1 (sources|verify|recheck|evidence) (\d{1,8}) (\d{1,8})",Line.rstrip(b"\r"))
			if(Match and int(Match[2])<=int(Match[3])==Current.get("count")):
				return dict(phase=Match[1].decode(),done=int(Match[2]),total=int(Match[3]))
	except (OSError,ValueError):
		return None
	return None


def desk_now(Root, Rows, Focus, Checked, Steps):
	"""Check the whole registered chain; bound only the number of details shown."""
	import result_record
	if(Checked is None):
		Checked = result_record.checked_rows(Root,dict(schema="mathdesk/claims-v1",claims=Rows),Focus)
	Index = {R["id"]:R for R in Checked}
	Target = Index[Focus]
	Keys = list(dict.fromkeys([Focus,*Target["needs"],*Target["closure"]]))
	def failures(Row):
		Found = {F["path"]:dict(role=F["role"],state=F["state"],path=F["path"]) for F in Row["files"]
			if F["state"] not in ("same","unbound")}
		for P in Row["check"].get("localSources",{}).get("problems",[]):
			Found[P["path"]] = dict(role="lean",path=P["path"],state=P["state"])
		return list(Found.values())
	def blocked(Row):
		return (failures(Row) or Row.get("gap") or Row["check"].get("appendix",{}).get("missing")
			or Row["check"]["code"] not in ("strict","external","reported") or Row["issues"])
	Cone = [Index[K] for K in Target["closure"] if K in Index]
	# Prefer an actual missing original over a derivative "stale" badge.
	Problem = next((R for R in Cone if failures(R)),None)
	if(not Problem):
		Problem = next((R for R in reversed(Cone) if blocked(R)),None)
	Counts = Counter("needs_check" if blocked(R) else R["check"]["code"] for R in Cone)
	View = dict(focus=Focus,source="已核对本项及全部登记前提；same/files 为与绑定版本一致的原件数/总数。",closure={},
		chain=dict(total=len(Cone),strict=Counts["strict"],external=Counts["external"],needs_check=Counts["needs_check"]))
	if(Counts["reported"]):
		View["chain"]["reported"] = Counts["reported"]
	if(len(Keys)>9):
		View["omitted"] = len(Keys)-9
		Keys = Keys[:8]+[Problem["id"] if Problem and Problem["id"] not in Keys[:8] else Keys[8]]
	for K in Keys:
		if(K not in Index):
			View["closure"][K] = dict(code="missing")
			continue
		R = Index[K]
		Info = R["check"]
		Files = R["files"]
		Item = dict(code=Info["code"],parents=R["needs"][:8],same=sum(F["state"]=="same" for F in Files),files=len(Files))
		if(Info.get("verification")):
			Item["verification"] = Info["verification"]
		if(any(F["state"]=="unbound" for F in Files)):
			Item["unbound"] = sum(F["state"]=="unbound" for F in Files)
		if(len(R["needs"])>8):
			Item["more_parents"] = len(R["needs"])-8
		if(Info.get("assumptions")):
			Item["assumptions"] = [S[:160] for S in Info["assumptions"][:2]]
		if(Info.get("tier") and Info["tier"]!="lean"):
			Item["tier"] = Info["tier"]
		Problems = failures(R)
		if(Sources:=Info.get("localSources")):
			Item["localSources"] = dict(total=Sources["total"],unavailable=len(Sources["problems"]))
		if(Problems):
			Item["other"] = Problems[:3]
			if(len(Problems)>3):
				Item["more"] = len(Problems)-3
		if(R is Problem and not Problems):
			Why = Info.get("appendix",{}).get("missing") or R["issues"]
			if(Why):
				Item["issue"] = Why[0][:240]
		View["closure"][K] = Item
	if(Problem):
		View["inspect"] = Problem["id"]
	InChain = {R["id"] for R in Cone}
	Active = [I for I in Steps if I["id"] in InChain and I["state"] not in ("sealed","recorded","history")]
	Pending = next((I for I in Active if I["id"]==Focus and I["state"] in ("revise","supply")),None)
	Pending = Pending or next(iter(Active),None) or next((I for I in Steps if I["id"]==Focus),None)
	if(Pending and Pending["state"] not in ("sealed","recorded")):
		View.update(start=Pending["id"],state=Pending["state"],next=Pending["action"]+" · "+Pending["title"])
		for K in ("successor","migrations","packet"):
			if(K in Pending):
				View[K] = Pending[K]
		if(Pending.get("missing")):
			View["missing_targets"] = Pending["missing"][:8]
	return View


def busy(Data):
	Work = {Key:"paused" for Key in Data.get("suspended",{})}
	Current = Data.get("current")
	if(Current and Current.get("status") in ("checking","incomplete")):
		Work[Current["claim"]] = "checking" if Current["status"]=="checking" else "retry"
	return Work


def brief(Root, Entries=(), *, Claim=None, Suggested=None, Main=(), Checked=None, Rows=None, Cache=None):
	"""Triage only; never execute a command or infer a verdict from project data."""
	ForReader = Checked is not None
	_, _, Data = progress(Root)
	Report = {}
	Paused = Data.get("suspended",{})
	if(Paused):
		Report["suspended"] = [dict(claim=K,**V["pause"]) for K,V in Paused.items()]
	if(Data.get("current")):
		Current = Data["current"]
		Report["current"] = {K:Current[K] for K in ("claim","targets","proof","lean_project","count","run","status") if K in Current}
		if(Live:=live_progress(Root,Current)):
			Report["current"]["progress"] = Live
	if(Rows is None):
		Rows = manifest_rows(Root,"state/claims.json",1_000_000,"mathdesk/claims-v1","claims")
	if(Data.get("last")):
		Report["last_checked_targets"] = Data["last"]
	Index = {R["id"]:R for R in Rows if R["kind"] in ("lemma","result","counterexample","method") and not R.get("aliasOf")}
	Notes,Tips = {},{}
	if(Rows):
		import review_handoff
		Notes = review_handoff.returns(Root,Rows,Cache)
		Tips = review_handoff.hints(Root,Rows)
	Current = (Data.get("current") or {}).get("claim")
	Busy = busy(Data)
	Uses = Counter(P for Row in Rows for P in Row.get("needs",[]))
	# A proof can have several locally checked lists. Count the manuscript once.
	Checks = Data["checked"]
	Proofs = {G["proof"] for G in Checks.values() if G.get("proof")}
	Watch = [K for K,R in Index.items() if K in Notes or K in Tips or (not R.get("formal") and
		(K in Checks or any(F["role"]=="proof" and F["path"] in Proofs for F in R.get("files",[]))))]
	Focus = Claim or Suggested or next((K for K in Notes if K in Index),None)
	Focus = Focus or (Current if Current in Index else None) or next((K for K in Tips if K in Index),None)
	Focus = Focus or next((K for K in (*Main,Data.get("last")) if K in Index),None)
	if(not Focus):
		Focus = next((K for K,R in Index.items() if R.get("formal")),None)
	if(Claim and not any(R["id"]==Claim for R in Rows)):
		raise ValueError("unknown claim: "+Claim)
	Requested = [Claim] if Claim else [*Watch,*(K for K in (Focus,) if K)]
	Candidates = [R for K,R in Index.items() if K not in Busy and not fresh(Root,Checks.get(K))
		and (R.get("formal") or {}).get("coverage")!="full" and not any(verification_note.identifies(F) for F in R.get("files",[]))]
	Candidates.sort(key=lambda R:-Uses[R["id"]])
	# Include only proposed corrections related to this focus and the queue.
	if(not Claim and Candidates):
		Corrected = review_handoff.successors(Rows)
		Requested += [R["id"] for R in Candidates if R["id"] in Corrected]
	Steps = []
	if(Requested):
		import proof_delivery
		Chosen = proof_delivery.related(Rows,Requested)
		if(Checked is None):
			Checked = proof_delivery.focused(Root,dict(schema="mathdesk/claims-v1",claims=Rows),Requested)
		Steps = proof_delivery.plan(Root,Checked,Chosen,Checks,Catalog=Rows,Notes=Notes,Tips=Tips,Busy=Busy)["items"]
	ByKey = {I["id"]:I for I in Steps}
	if(ForReader):
		Report["corrections"] = {K:I["successor"] for K,I in ByKey.items() if "successor" in I}
	Sidelined = {K for K,I in ByKey.items() if I.get("successor") or I["state"] in ("sealed","recorded","reuse","blind_sent","paper_sent")}
	if(Candidates):
		Inspect = [R for R in Candidates if R["id"] not in Sidelined]
		Inspect.sort(key=lambda R:0 if R["id"] in Notes else 1)
		if(Inspect):
			Report["inspect_first"] = [dict(id=R["id"],title=R["title"][:140],used_by=Uses[R["id"]]) for R in Inspect[:3]]
	elif(not Rows):
		for Entry in Entries:
			Note = Entry["note"]
			if(Note["kind"] in ("lemma","reduction","counterexample") and Note["id"] not in Busy and not fresh(Root,Checks.get(Note["id"]))):
				Report["inspect_first"] = [dict(id=Note["id"],title=Note["topic"])]
				break
	Waiting = [I for I in Steps if I["id"] in Watch and I["state"] not in ("sealed","recorded","history")
		and (I["id"] in Notes or I["id"] in Tips or I["state"]=="retry" or I.get("local"))]
	if(Waiting and not Claim and not Suggested and not Current):
		Focus = Waiting[0]["id"]
	# Authors often run the check before the article is registered.
	if(not Claim):
		Bound = {F["path"] for R in Rows for F in R.get("files",[]) if F["role"]=="proof"}
		Waiting += [dict(id=K,state="register",action="登记本稿证明、前提和核验说明")
			for K,G in Checks.items() if K not in Index and G.get("request") and G.get("proof") not in Bound and fresh(Root,G)]
	if(Waiting):
		Report["delivery"] = dict(pending=len(Waiting),claims=[I["id"] for I in Waiting[:3]],
			next=Waiting[0]["action"],state=Waiting[0]["state"])
		if(ForReader):
			Report["delivery"]["items"] = [{K:I[K] for K in ("id","state","action")} for I in Waiting]
	if(Focus):
		Row = next(R for R in Rows if R["id"]==Focus)
		Proofs = {F["path"] for F in Row.get("files",[]) if F["role"]=="proof"}
		Batches = [dict(claim=K,count=G["count"],batch=G["batch"],**({"request":G["request"]} if G.get("request") else {})) for K,G in Checks.items()
			if G.get("batch") and (G.get("proof") in Proofs and fresh(Root,G) or assembly_copy(Root,Row,G))]
		if(Batches and not ForReader):
			Report["check_inputs"] = Batches
		View = Report["desk_now"] = desk_now(Root,Rows,Focus,Checked,Steps)
		Returned = next((K for K in (Focus,View.get("start")) if K in Notes and not ByKey.get(K,{}).get("successor")),None)
		if(Returned):
			Report["review_return"] = Notes[Returned]
	return Report


def stamps(Root, Goal):
	Project = local(Root,Goal["lean_project"]) if Goal.get("lean_project") else Root
	Targets = local(Root,Goal["targets"])
	Paths = [Targets]+[local(Project,T["file"]) for T in json.loads(Targets.read_bytes())["targets"]]
	if(Goal.get("proof")):
		Paths.append(local(Root,Goal["proof"]))
	return {P.relative_to(Root).as_posix():P.stat().st_mtime_ns for P in Paths}


def source_matches(Root, Goal):
	Snapshot = Goal.get("isolated")
	if(not Snapshot):
		return True  # A pre-isolation record still uses its original stamps.
	Project = local(Root,Goal["lean_project"]) if Goal.get("lean_project") else Root
	return (state.file_hash(local(Root,Goal["targets"]))==Goal["target_list_sha256"]
		and (not Goal.get("proof") or state.file_hash(local(Root,Goal["proof"]))==Goal["proof_sha256"])
		and all(state.file_hash(local(Project,Path(K).as_posix()))==V for K,V in Snapshot["sources"].items())
		and not any(local(Project,Path(K).as_posix()).is_file() for K in Snapshot["absent"]))


def fresh(Root, Goal):
	"""Fast negative filter for author checks, never evidence of a seal."""
	try:
		return bool(Goal and Goal.get("status")=="checked_targets" and Goal.get("inputs")
			and source_matches(Root,Goal)
			and all(local(Root,K).stat().st_mtime_ns==V or
				(K==Goal.get("proof") and state.file_hash(local(Root,K))==Goal["proof_sha256"])
				for K,V in Goal["inputs"].items()))
	except (OSError,ValueError,KeyError,TypeError):
		return False


def assembly_copy(Root, Row, Run):
	"""Locate an author batch after staging, never transplant a grade between paths."""
	if(not isinstance(Run,dict) or not str(Run.get("proof")).startswith(".research-state/assembly/")
		or Run.get("claim")!=Row["id"] or not Row.get("binding") or Row.get("formal")):
		return False
	try:
		Original = Run["proof"].removesuffix("proof.md")
		Target = "research/results/"+Row["id"]+"/"
		Source = "verification/Join"+Row["id"]+".lean"
		Expected = {"proof.md":Run["proof_sha256"],"verification/targets.json":Run["target_list_sha256"]}
		if(Run["targets"]!=Original+"verification/targets.json" or not fresh(Root,Run)):
			return False
		Expected[Source] = state.file_hash(local(Root,Original+Source))
		if(state.file_hash(local(Root,Run["lean_project"]+"/"+Path(Source).name))!=Expected[Source]):
			return False
		return ({F["path"]:F.get("sha256") for F in Row["files"]}=={Target+N:H for N,H in Expected.items()}
			and all(state.file_hash(local(Root,Target+N))==H for N,H in Expected.items())
			and all(state.file_hash(local(Root,Original+N))==Expected[N] for N in ("proof.md","verification/targets.json")))
	except (OSError,ValueError,KeyError,TypeError):
		return False
