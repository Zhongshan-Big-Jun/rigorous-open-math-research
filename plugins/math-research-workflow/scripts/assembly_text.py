"""Render the source part of a fixed assembly plan. No Lean installation required."""
import re


def compose(Spec):
	"""Render only closed applications and conjunctions. Never infer a type or certify a result."""
	Imports,Active = set(),set()
	Nodes = Spec["nodes"]
	if(not isinstance(Nodes,dict) or not 1<=len(Nodes)<=256):
		raise ValueError("expected a small closed proof plan")
	def name(Value):
		if(not isinstance(Value,str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9']*(?:\.[A-Za-z_][A-Za-z_0-9']*)*",Value) or len(Value)>512):
			raise ValueError("use an ordinary qualified Lean name")
		return Value
	def statement(Type):
		if(not isinstance(Type,str) or not Type.strip() or len(Type)>32000 or
			re.search(r"--|/-|-/|:=|[;#\x00-\x08\x0b-\x1f\x7f\x60]|\b(by|sorry|admit|axiom|unsafe|theorem|def|where|macro|run_cmd|run_tac|syntax|elab|set_option|instance)\b",Type)):
			raise ValueError("use a fixed proposition without commands, tactics or placeholders")
		return " ".join(Line.strip() for Line in Type.splitlines())
	def pair(Values):
		if(len(Values)<2):
			raise ValueError("a conjunction needs at least two proofs")
		Tail = Values[-1]
		for V in reversed(Values[:-1]):
			Tail = "(And.intro "+V+" "+Tail+")"
		return Tail
	Remaining = 512
	def visit(Key):
		nonlocal Remaining
		Remaining -= 1
		if(Key in Active or Remaining<0 or len(Active)>=64):
			raise ValueError("circular or oversized assembly")
		Node = Nodes[Key]
		if("declaration" in Node):
			if(set(Node)!={"module","declaration"} or Node["declaration"]==Spec["declaration"]):
				raise ValueError("a goal cannot be its own premise")
			Imports.add(name(Node["module"]))
			return "(@"+name(Node["declaration"])+")"
		Active.add(Key)
		Children = Node["inputs"]
		if(not isinstance(Children,list) or not Children or len(set(Children))!=len(Children)):
			raise ValueError("supply distinct, nonempty inputs")
		Parts = [visit(K) for K in Children]
		if(Node["op"]=="and"):
			Term = pair(Parts)
		elif(Node["op"] in ("apply","packed")):
			if("declaration" not in Nodes[Node["rule"]]):
				raise ValueError("use a named conditional theorem")
			Rule = visit(Node["rule"])
			Term = Rule+" "+(pair(Parts) if Node["op"]=="packed" else " ".join(Parts))
		else:
			raise ValueError("unsupported proof step")
		Active.remove(Key)
		return "(show "+statement(Node["expected_type"])+" from "+Term+")" if Key!=Spec["goal"] else Term
	Root = Nodes[Spec["goal"]]
	Type = statement(Root["expected_type"])
	Term = visit(Spec["goal"])
	if(len(Type)+len(Term)>150000):
		raise ValueError("split the candidate into smaller theorems")
	Source = "".join("import "+Module+"\n" for Module in sorted(Imports))
	Source += "\ntheorem "+name(Spec["declaration"])+" :\n    "+Type+" :=\n  "+Term+"\n"
	return dict(status="candidate",exact_root_passed=False,source=Source)
