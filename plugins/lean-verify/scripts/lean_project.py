#!/usr/bin/env python3
"""Optional integration for projects with frozen targets or saved compiler profiles.

Run this from a trusted lean-verify installation, not the incoming project.
Plain compilation and exact-target verification do not require this adapter.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import uuid

from lean_runtime import workflow_scripts

HERE = Path(__file__).resolve().parent
DEVELOPER = HERE/"lean_develop.py"
WORKFLOW = workflow_scripts(HERE)
if(not (WORKFLOW/"math_harness.py").is_file()):
	sys.exit("Project actions need the companion math-research-workflow. For standalone checks use lean_develop.py or verify_lean_project.py.")
sys.path.insert(1,str(WORKFLOW))

import lean_profiles
import math_harness
import reading_materials as reading
from reading_materials import local, require_text
import research_state as state
import result_record as results
from lean_step import fresh, progress, source_matches, stamps
from proof_assembly import candidate, check, inspect_project, location, prepare


def switch(Root, Args, Claim):
	if(Args.output or Args.targets or Args.proof or Args.lean_project or Args.revise):
		raise ValueError("switch only restores saved inputs; run lean separately")
	with state.writer_lock(local(Root,".research-state/lean-step.lock")):
		Pathname, Old, Data = progress(Root)
		Current = Data.get("current")
		Paused = Data.setdefault("suspended",{})
		if(Args.suspend):
			if(not Current or Current["claim"]!=Claim or Claim in Paused):
				raise ValueError("select the current result to suspend")
			if(Current["status"]=="checking"):
				raise ValueError("reconcile the interrupted run by ID before changing branches")
			Current["pause"] = dict(kind=Args.suspend,reason=require_text(Args.reason,"--reason",600),
				until=require_text(Args.until,"--until",600))
			Paused[Claim] = Data.pop("current")
			Result = dict(Current,status="suspended")
		else:
			if(Current or Claim not in Paused):
				raise ValueError("finish or suspend the active result, then resume a saved claim")
			Result = Data["current"] = Paused.pop(Claim)
			Result.pop("pause")
		state.atomic_write(Pathname,state.json_bytes(Data),Old)
		return Result


def summary(Goal):
	"""Do not send the private dependency inventory back into every author turn."""
	Answer = dict(Goal)
	Scope = Answer.pop("isolated",None)
	if(Scope):
		Answer["isolated_sources"] = sum(K.endswith(".lean") for K in Scope["sources"])
	return Answer


def run_check(Root, Args):
	Claim = require_text(Args.claim,"claim",72)
	if(Args.suspend or Args.resume):
		return switch(Root,Args,Claim)
	if(not Args.targets or Args.reason or Args.until):
		raise ValueError("supply --targets for a check; --reason and --until accompany --suspend")
	Project = local(Root,Args.lean_project) if Args.lean_project else Root
	Targets = local(Root,Args.targets)
	if(not Project.is_dir() or not Targets.is_file() or Targets.stat().st_size>1_000_000):
		raise ValueError("use a local Lean project and a project-relative targets JSON")
	RawTargets = Targets.read_bytes()
	Document = json.loads(RawTargets)
	Items = Document.get("targets") if isinstance(Document,dict) else None
	if(not isinstance(Items,list) or not Items):
		raise ValueError("list all exact targets for this result")
	Ids = []
	for Item in Items:
		for Field in ("id","file","declaration","expected_type"):
			require_text(Item[Field],Field,1_000_000)
		local(Project,Item["file"])
		Ids.append(Item["id"])
	if(len(set(Ids))!=len(Ids)):
		raise ValueError("duplicate target id")
	Goal = dict(claim=Claim,targets=Args.targets,lean_project=Args.lean_project,
		target_list_sha256=state.digest(RawTargets),count=len(Ids))
	if(Args.proof):
		Proof = local(Root,Args.proof)
		if(not Proof.is_file()):
			raise ValueError("missing proof text")
		Goal.update(proof=Args.proof,proof_sha256=state.file_hash(Proof))
	Profile = None
	if(Args.output and (getattr(Args,"environment",None) or getattr(Args,"managed_output",False))):
		Profile = lean_profiles.resolve(Args.workspace/"storage",Project,Args)
		if(Profile):
			Goal["environment"] = Profile["name"]
	from contextlib import nullcontext
	import storage_access
	Guard = storage_access.lease(getattr(Args,"workspace",None)) if Args.output else nullcontext()
	with Guard, state.writer_lock(local(Root,".research-state/lean-step.lock")):
		Pathname, Old, Data = progress(Root)
		if(Claim in Data.get("suspended",{})):
			raise ValueError("use --resume before revising or checking this suspended result")
		Current = Data.get("current")
		if(Current and Current["claim"]!=Claim):
			raise ValueError("finish or suspend the pending result: "+Current["claim"])
		if(not Current and Claim in Data["checked"]):
			Current = Data["checked"].pop(Claim)
			if(Data.get("last")==Claim):
				del Data["last"]
			if(not Args.output and fresh(Root,Current) and all(Current.get(K)==Goal.get(K) for K in (*Goal,"proof") if K!="attention")):
				return summary(Current)
		if(Current and any(Current.get(K)!=Goal.get(K) for K in (*Goal,"proof") if K!="attention")):
			Reason = require_text(Args.revise,"--revise: explain the corrected target or proof",600)
			Data.setdefault("revisions",[]).append(dict(previous=Current,reason=Reason))
		elif(Current and not Args.output and Current["status"]!="checked_targets"):
			return Current
		elif(Current and Current.get("status")=="checking"):
			Reason = require_text(Args.revise,"--revise: reconcile the previous run before retrying",600)
			Data.setdefault("revisions",[]).append(dict(previous=Current,reason=Reason))
		if(Args.output):
			if(not DEVELOPER.is_file()):
				raise ValueError("lean_develop.py is missing from this lean-verify installation")
			Output = Args.output.resolve()
			if(Output.is_relative_to(Root) or Root.is_relative_to(Output)):
				raise ValueError("use a separate evidence directory outside the research project")
			Run = uuid.uuid4().hex
			Goal.update(run=Run,status="checking",inputs=stamps(Root,Goal))
		else:
			Goal["status"] = "planned"
		Data["current"] = Goal
		Started = state.json_bytes(Data)
		state.atomic_write(Pathname,Started,Old)
		if(not Args.output):
			return Goal
		Directory = Output / Run
		Directory.mkdir(parents=True)
		Note = lean_profiles.note_run(Root,Directory,Goal,Args)
		Command = [sys.executable,"-B","-X","utf8",str(DEVELOPER),"--project",str(Project),
			"--output",str(Directory),"--lean",Args.lean,"--lake",Args.lake,"--timeout",str(Args.timeout)]
		if(Args.direct):
			Command.append("--direct")
		Command += ["verify","--targets",str(Targets),"--isolate"]
		Log = Directory / "verify.log"
		Trace = local(Root,".research-state/verification/"+Run+".log")
		Trace.parent.mkdir(parents=True,exist_ok=True)
		with Log.open("wb") as Stream, Trace.open("xb") as Progress:
			Process = subprocess.run(Command,stdout=Stream,stderr=Progress,
				env=lean_profiles.environment(Profile) if Profile else None,**state.hidden_child_options())
		# Keep stdout a machine-readable JSON document even for an incomplete check.
		Passed = False
		if(Process.returncode==0):
			Result = json.loads(Log.read_bytes())
			if("isolated" in Result):
				Goal["isolated"] = Result["isolated"]
			try:
				Passed = (Result.get("exact_root_passed") is True and Result["batch"]["current"] is True
					and Result["target_list_sha256"]==Goal["target_list_sha256"] and Targets.read_bytes()==RawTargets
					and Goal["inputs"]==stamps(Root,Goal) and source_matches(Root,Goal)
					and [R["id"] for R in Result["targets"] if R["exact_root_passed"] is True]==Ids
					and (not Args.proof or state.file_hash(Proof)==Goal["proof_sha256"]))
			except (OSError,ValueError) as Error:
				Goal["input_error"] = str(Error)
		Goal.update(status="checked_targets" if Passed else "incomplete",at=state.utc_now())
		if(Passed):
			# A pointer back to verify.log's checked declarations, never a submission.
			if(all(isinstance(T.get("axioms"),list) for T in Result["targets"])):
				Goal["declarations"] = [{K:T[K] for K in ("id","declaration","axioms","manifest_sha256")} for T in Result["targets"]]
			Goal["batch"] = str(Directory / "development-result.json")
			try:
				import flow_assets
				Usage = flow_assets.detect(Root,Goal,Result,Directory)
				if(Usage):
					Goal["premise_hint"] = Usage
			except (KeyError,ValueError,OSError,TypeError,IndexError,AttributeError,RecursionError) as Error:
				Goal["premise_hint"] = dict(advisory=True,error=str(Error)[:240])
			import review_handoff
			try:
				Handoff = review_handoff.enqueue(Directory,Goal,getattr(Args,"host_tools",None))
				Goal["request"] = Handoff["request"]
			except (OSError,ValueError) as Error:
				Handoff = dict(error=str(Error))
			Data["checked"][Claim] = Data.pop("current")
			Data["last"] = Claim
		state.atomic_write(Pathname,state.json_bytes(Data),Started)
		Answer = dict(summary(Goal),log=str(Log))
		Notice = lean_profiles.note_run(Root,Directory,Goal,Args)
		if(Notice or Note):
			Answer["storage_warning"] = Notice or Note
		if(Process.returncode and Trace.stat().st_size):
			Answer["diagnostics"] = str(Trace)
		if(Passed):
			Answer["handoff"] = Handoff
			Answer["next"] = "请在核验说明中写清本次检查的声明和编译情况。提交只附源码，按需复审。"
		return Answer


def verify(Root, Args):
	"""Only the explicit local execution path can enter a compiler. Verify the same bytes again on return."""
	check(Args.ticket and Args.lean_project,"请先准备并核对本版任务，指定 --ticket 和独立的 --lean-project")
	Info,Index,Tree,Order = inspect_project(Root,Args.claim)
	check(Info["state"]=="ready" and Info["version"]==Args.ticket,"组装任务已失效，请复查目标和前提")
	check(not Info["relative"],"依赖外部公理，须分别核查其声明、原文和查库记录，经相对封装复核，不进入严格自动核验")
	Dir = location(Info)
	File,Files = candidate(Root,Info,Index,Tree,Order)
	Pointer = reading.local(Root,Dir+"/request.json")
	Request = dict(schema="mathdesk/assembly-v1",**Info,files={K:state.digest(V) for K,V in Files.items()})
	def current():
		check(Pointer.read_bytes()==state.json_bytes(Request) and all(reading.local(Root,Dir+"/"+Name).read_bytes()==Body for Name,Body in Files.items()),"组装候选已经变化")
	current()
	Project = reading.local(Root,Args.lean_project)
	check(Project.is_dir(),"请先准备可信的独立 Lean 工程")
	def sources():
		for K in Info["inputs"]:
			Piece = Index[K]["check"]["piece"]
			Pathname = reading.local(Project,Piece["file"])
			check(Pathname.is_file() and state.file_hash(Pathname)==Piece["source"],"须使用已核对的同版原件: "+Piece["file"])
	sources()
	state.preserve_blob(reading.local(Project,File),Files["verification/"+File])
	from argparse import Namespace
	Opts = Namespace(**vars(Args))
	Opts.claim,Opts.proof,Opts.targets = Info["result"],Dir+"/proof.md",Dir+"/verification/targets.json"
	Opts.reason = Opts.until = Opts.suspend = Opts.resume = None
	Outcome = run_check(Root,Opts)
	current()
	sources()
	check(reading.local(Project,File).read_bytes()==Files["verification/"+File],"已检查的组装文件改变")
	check(inspect_project(Root,Args.claim)[0]==Info,"核验过程中前提有变化，请按新版本复查")
	Response = dict(Info,state="incomplete",folder=Dir,lean=Outcome)
	if(Outcome["status"]=="checked_targets"):
		Response["state"] = "checked_targets"
		Response["next"] = "核对所查声明和实际范围，随稿登记核验说明。独立复审按需另行委托。"
		if(Args.stage):
			stage(Root,Info,Index,Files,File,Args.stage)
			Response["draft"] = Info["result"]
	return Response


def stage(Root, Info, Index, Files, Name, Author):
	"""Register one new unapproved manuscript without altering a question or previous proof."""
	import project_modules as modules
	Key = Info["result"]
	Goal = Index[Info["goal"]]
	Prefix = modules.RESULTS+Key+"/"
	Row = dict(id=Key,kind="result",title=Goal["title"],text=Goal["assembly"]["statement"],
		author_ids=[reading.require_text(Author,"author",200)],needs=Info["inputs"],
		links=[dict(type="question",id=Goal["id"])],files=[])
	for Pathname,Role,Locator in (("proof.md","proof","证明"),("verification/"+Name,"lean",Goal["assembly"]["declaration"]),
		("verification/targets.json","build","targets")):
		Row["files"].append(dict(path=Prefix+Pathname,role=Role,locator=Locator,sha256=state.digest(Files[Pathname])))
	with state.writer_lock(reading.local(Root,".research-state/claims.lock")):
		check(inspect_project(Root,Goal["id"])[0]==Info,"前提或成果编号已变化")
		Target = reading.local(Root,Prefix+"claim.json" if modules.enabled(Root) else "state/claims.json")
		Old = state.read_optional(Target)
		results.bind(Row,Index,Root)
		if(modules.enabled(Root)):
			check(Old is None and modules.CLAIM.fullmatch(Prefix+"claim.json"),"成果目录已存在或编号无效")
			Body = Row
		else:
			Body = json.loads(Old) if Old else dict(schema="mathdesk/claims-v1",claims=[])
			Body["claims"].append(Row)
		Raw = state.json_bytes(Body)
		check(len(Raw)<=1_000_000,"登记文件过大")
		for K,Bytes in Files.items():
			state.preserve_blob(reading.local(Root,Prefix+K),Bytes)
		state.atomic_write(Target,Raw,Old)


def profile_command(Name, Arguments):
	"""Use a saved local profile only on an explicit author-side invocation."""
	import storage_access
	Parser = argparse.ArgumentParser(add_help=False,allow_abbrev=False)
	Parser.add_argument("--environment")
	Parser.add_argument("--workspace",type=Path)
	Args,Rest = Parser.parse_known_args(Arguments)
	Scripts = {"develop":DEVELOPER,"submission":HERE/"lean_submission.py","evidence":HERE/"lean_evidence.py"}
	if(Args.environment):
		Rest = lean_profiles.bind_command(Name,Args,Rest)
	with storage_access.lease(Args.workspace):
		sys.exit(subprocess.run([sys.executable,"-B","-X","utf8",str(Scripts[Name]),*Rest]).returncode)


def command():
	if(len(sys.argv)>1 and sys.argv[1] in ("develop","evidence","submission")):
		profile_command(sys.argv[1],sys.argv[2:])
	Parser = argparse.ArgumentParser(description=__doc__,epilog="For a saved environment: develop, evidence or submission --environment NAME followed by the native tool arguments.")
	Sub = Parser.add_subparsers(dest="action",required=True)
	lean_profiles.arguments(Sub)
	for Action in ("lean","assemble"):
		P = Sub.add_parser(Action)
		P.add_argument("--project",type=Path,required=True)
		P.add_argument("--host-tools",help="optional proof review handoff")
		if(Action=="assemble"):
			P.add_argument("--claim",required=True,help="problem with a fixed assembly target")
			P.add_argument("--prepare",action="store_true",help="write an immutable local candidate only")
			P.add_argument("--ticket",help="version returned when preparing this candidate")
			P.add_argument("--stage",metavar="AUTHOR",help="after a successful root check, register an unreviewed draft")
			P.add_argument("--lean-project",help="trusted project-relative isolated Lean source directory")
			P.add_argument("--output",type=Path,help="explicitly run Lean, saving evidence outside this research project")
			P.add_argument("--revise")
		else:
			P.add_argument("--claim", required=True)
			P.add_argument("--targets", help="project-relative lean-verify target list")
			Switch = P.add_mutually_exclusive_group()
			Switch.add_argument("--suspend",choices=("math","tool"),help="save this branch without treating it as proved")
			Switch.add_argument("--resume",action="store_true",help="restore without executing")
			P.add_argument("--reason")
			P.add_argument("--until",help="condition for revisiting the blocker")
			P.add_argument("--proof", help="project-relative original statement and proof")
			P.add_argument("--lean-project", help="project-relative Lean root, if nested")
			P.add_argument("--revise", help="why the original inputs needed correction")
			P.add_argument("--output", type=Path, help="external evidence directory; omit to plan without execution")
		P.add_argument("--lean",default="lean")
		P.add_argument("--lake",default="lake")
		P.add_argument("--direct",action="store_true")
		P.add_argument("--timeout",type=float,default=60)
		P.add_argument("--managed-output",action="store_true",help="verify in the private workspace; never combine with --output")
		P.add_argument("--environment",help="registered prebuilt Lean environment")
		P.add_argument("--workspace",type=Path,help="trusted local workspace for this batch")
	Args = Parser.parse_args()
	if(Args.action=="environment"):
		return lean_profiles.cli(Args)
	Root = math_harness.project(Args.project)
	lean_profiles.configure(Root,Args)
	if(Args.action=="lean"):
		return math_harness.result(lean=run_check(Root,Args))
	if(Args.output):
		check(not Args.prepare,"先准备任务，再分别核验")
		return math_harness.result(assembly=verify(Root,Args))
	check(not Args.stage and not Args.ticket,"只有核验时才可指定 --stage 或 --ticket")
	return math_harness.result(assembly=prepare(Root,Args.claim) if Args.prepare else inspect_project(Root,Args.claim)[0])


if __name__=="__main__":
	math_harness.main(command)
