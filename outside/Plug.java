// SASHIMI: plugs our code into the COMPILED classes of the app. Upstream's source is never edited, so how its lines
// are written (wording, layout, order) does not matter here. What matters is the few names below: if one of them is gone,
// or nothing uses it any more, this stops the build and says which.
//
// Run by sashimi.gradle as: java -cp asm.jar:asm-tree.jar Plug.java <classes folder> <features>
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public class Plug implements Opcodes {
    static String APP = "dev/nxnative/android/";   // the app's own package as a path with a / at the end: the 3rd argument says (upstream renamed it in 0.2.3)
    static final String KEPT = "$sashimi";   // upstream's own method, renamed, when ours wraps it

    static final Map<String, ClassNode> classes = new TreeMap<>();
    static final Map<String, Path> files = new TreeMap<>();
    static final Set<String> changed = new TreeSet<>();
    static final List<String> problems = new ArrayList<>();   // each one STOPS the build
    static final List<String> warnings = new ArrayList<>();   // each one is only reported: the build goes on

    public static void main(String[] args) throws IOException {
        Path dir = Path.of(args[0]);
        Set<String> features = new HashSet<>(Arrays.asList(args[1].split(",")));
        if (args.length > 2 && !args[2].isEmpty()) APP = args[2].endsWith("/") ? args[2] : args[2] + "/";
        try (Stream<Path> walk = Files.walk(dir)) {
            for (Path p : walk.filter(p -> p.toString().endsWith(".class")).collect(Collectors.toList())) {
                ClassNode c = new ClassNode();
                new ClassReader(Files.readAllBytes(p)).accept(c, 0);
                classes.put(c.name, c);
                files.put(c.name, p);
            }
        }
        if (features.contains("updater")) updater();
        if (features.contains("fps")) fps();
        if (features.contains("picker")) picker();
        for (String w : warnings) System.out.println("SASHIMI WARNING: " + w);
        if (!problems.isEmpty()) {
            for (String p : problems) System.out.println("SASHIMI STOP: " + p);
            System.exit(1);
        }
        for (String name : changed) {
            ClassWriter w = new ClassWriter(ClassWriter.COMPUTE_MAXS);   // the code added here has no jumps: frames stay as they are
            classes.get(name).accept(w);
            Files.write(files.get(name), w.toByteArray());
        }
        System.out.println("SASHIMI: plugged " + args[1] + " into " + (changed.isEmpty() ? "nothing new" : String.join(", ", changed)));
    }

    // ---- the features ----

    /** Where the app looks for updates, and which file of a release it takes */
    static void updater() {
        String ours = APP + "SashimiUpdates";
        String release = "L" + APP + "UpdateCheck$Release;";
        replace("Updater", "sources", "(Landroid/content/Context;)Ljava/util/List;", ours, "sources");
        firstArgument("UpdateCheck", "apk", "(" + release + ")L" + APP + "UpdateCheck$Asset;", ours, "ownFiles", "(" + release + ")" + release);
        // a hook nobody calls does nothing
        requireCall(APP + "Updater", "sources", "the app no longer asks Updater.sources where to look for updates");
        requireCall(APP + "UpdateCheck", "apk", "the app no longer picks a release's file with UpdateCheck.apk");
        // and there must be no second way to upstream's list of sources
        for (ClassNode c : classes.values()) {
            if (c.name.equals(APP + "UpdateCheck") || c.name.startsWith(APP + "UpdateCheck$")) continue;
            for (MethodNode m : c.methods)
                for (AbstractInsnNode i : m.instructions)
                    if (i instanceof FieldInsnNode f && f.owner.equals(APP + "UpdateCheck") && f.name.equals("SOURCES"))
                        problems.add(c.name + "." + m.name + " reads UpdateCheck.SOURCES (the original app's releases) directly");
        }
    }

    /** 50 and 55 fps in the frame limit lists */
    static void fps() {
        newLists();   // before anything is changed
        String ours = APP + "SashimiFps";
        after("FrameRateCaps", "menu", "()[I", ours, "list");
        after("FrameRateCaps", "rates", "(I)[I", ours, "list");
        after("FrameRateCaps", "normalize", "(II)I", ours, "round");
        after("FrameRateCaps", "migrate", "(IZZ)Ljava/lang/Integer;", ours, "migrated");
        after("Prefs", "paceOf", "(I)I", ours, "round");
        appendToList("Prefs", "PACE_CAPS", "[I", ours);
        appendToList("Recommend", "PACE", "[Ljava/lang/String;", ours);
        // the chosen limit must still travel from the menus to the game
        requireCallFromOutside(APP + "FrameRateCaps", "menu", "no screen builds its frame limit list from FrameRateCaps.menu() any more");
        requireCall(APP + "Prefs", "paceOf", "saved frame limits are no longer read through Prefs.paceOf");
        requireCall(APP + "Native", "fpsLimitSet", "the running game is no longer told a new frame limit (Native.fpsLimitSet)");
        requireText(null, "DM_FPS_LIMIT=", "the chosen frame limit is no longer handed to the game as DM_FPS_LIMIT");
    }

    /** The create-shortcut screen is a whole file of ours; it needs the launch entry to take the game as "title_id" */
    static void picker() {
        requireText(APP + "FrontendLaunch", "title_id", "the launch entry no longer takes the game as \"title_id\"");
    }

    // ---- hooks ----

    static MethodNode find(ClassNode c, String name, String desc) {
        return c.methods.stream().filter(m -> m.name.equals(name) && m.desc.equals(desc)).findFirst().orElse(null);
    }

    static MethodNode target(String cls, String name, String desc) {
        ClassNode c = classes.get(APP + cls);
        MethodNode m = c == null ? null : find(c, name, desc);
        if (m == null || (m.access & ACC_STATIC) == 0) {
            problems.add("the static method " + cls + "." + name + desc + " is gone");
            return null;
        }
        return m;
    }

    static boolean calls(MethodNode m, String owner) {
        for (AbstractInsnNode i : m.instructions)
            if (i instanceof MethodInsnNode c && c.owner.equals(owner)) return true;
        return false;
    }

    static void load(InsnList out, Type[] args) {
        int slot = 0;
        for (Type t : args) {
            out.add(new VarInsnNode(t.getOpcode(ILOAD), slot));
            slot += t.getSize();
        }
    }

    /** The method's body becomes: return ours(same arguments) */
    static void replace(String cls, String name, String desc, String owner, String ours) {
        MethodNode m = target(cls, name, desc);
        if (m == null || calls(m, owner)) return;
        InsnList code = new InsnList();
        load(code, Type.getArgumentTypes(desc));
        code.add(new MethodInsnNode(INVOKESTATIC, owner, ours, desc));
        code.add(new InsnNode(Type.getReturnType(desc).getOpcode(IRETURN)));
        m.instructions = code;
        m.tryCatchBlocks = new ArrayList<>();
        m.localVariables = null;
        changed.add(APP + cls);
    }

    /** The method gets its first argument from us: first = ours(first) */
    static void firstArgument(String cls, String name, String desc, String owner, String ours, String oursDesc) {
        MethodNode m = target(cls, name, desc);
        if (m == null || calls(m, owner)) return;
        InsnList code = new InsnList();
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new MethodInsnNode(INVOKESTATIC, owner, ours, oursDesc));
        code.add(new VarInsnNode(ASTORE, 0));
        m.instructions.insert(code);
        changed.add(APP + cls);
    }

    /** Callers get ours(upstream's result, same arguments) */
    static void after(String cls, String name, String desc, String owner, String ours) {
        ClassNode c = classes.get(APP + cls);
        if (c != null && find(c, name + KEPT, desc) != null) return;   // already plugged
        MethodNode m = target(cls, name, desc);
        if (m == null) return;
        Type result = Type.getReturnType(desc);
        Type[] args = Type.getArgumentTypes(desc);
        String oursDesc = "(" + result.getDescriptor() + Arrays.stream(args).map(Type::getDescriptor).collect(Collectors.joining()) + ")" + result.getDescriptor();
        MethodNode wrapper = new MethodNode(m.access, name, desc, m.signature, null);
        m.name = name + KEPT;
        m.access |= ACC_SYNTHETIC;
        load(wrapper.instructions, args);
        wrapper.instructions.add(new MethodInsnNode(INVOKESTATIC, c.name, name + KEPT, desc));
        load(wrapper.instructions, args);
        wrapper.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, ours, oursDesc));
        wrapper.instructions.add(new InsnNode(result.getOpcode(IRETURN)));
        c.methods.add(wrapper);
        changed.add(c.name);
    }

    /** A list kept in a field: once the class has filled it, field = ours.stored(field) */
    static void appendToList(String cls, String field, String desc, String owner) {
        ClassNode c = classes.get(APP + cls);
        FieldNode f = c == null ? null : c.fields.stream().filter(x -> x.name.equals(field) && x.desc.equals(desc)).findFirst().orElse(null);
        MethodNode init = c == null ? null : find(c, "<clinit>", "()V");
        if (f == null || (f.access & ACC_STATIC) == 0 || init == null) {
            problems.add("the list " + cls + "." + field + " is gone");
            return;
        }
        if (calls(init, owner)) return;
        for (AbstractInsnNode i : init.instructions.toArray()) {
            if (i.getOpcode() != RETURN) continue;
            InsnList code = new InsnList();
            code.add(new FieldInsnNode(GETSTATIC, c.name, field, desc));
            code.add(new MethodInsnNode(INVOKESTATIC, owner, "stored", "(" + desc + ")" + desc));
            code.add(new FieldInsnNode(PUTSTATIC, c.name, field, desc));
            init.instructions.insertBefore(i, code);
        }
        changed.add(c.name);
    }

    // ---- checks on the compiled app ----

    static void requireCall(String owner, String name, String why) {
        for (ClassNode c : classes.values())
            for (MethodNode m : c.methods)
                for (AbstractInsnNode i : m.instructions)
                    if (i instanceof MethodInsnNode x && x.owner.equals(owner) && x.name.equals(name)) return;
        problems.add(why);
    }

    static void requireCallFromOutside(String owner, String name, String why) {
        for (ClassNode c : classes.values()) {
            if (c.name.equals(owner)) continue;
            for (MethodNode m : c.methods)
                for (AbstractInsnNode i : m.instructions)
                    if (i instanceof MethodInsnNode x && x.owner.equals(owner) && x.name.equals(name)) return;
        }
        problems.add(why);
    }

    /** A piece of text in the code of one class (and its inner classes), or of any class when cls is null */
    static void requireText(String cls, String text, String why) {
        for (ClassNode c : classes.values()) {
            if (cls != null && !c.name.equals(cls) && !c.name.startsWith(cls + "$")) continue;
            for (MethodNode m : c.methods)
                for (AbstractInsnNode i : m.instructions) {
                    if (i instanceof LdcInsnNode l && l.cst instanceof String s && s.contains(text)) return;
                    if (i instanceof InvokeDynamicInsnNode d)   // text joined with + can be kept here
                        for (Object a : d.bsmArgs) if (a instanceof String s && s.contains(text)) return;
                }
        }
        problems.add(why);
    }

    /**
     * Warns (does not stop) when a list of frame rates with 45 and 40 appears somewhere new: it may need 55 and 50 too, or it may be something
     * else that only looks like a menu (a table that decodes the game's status bits, say). The worst outcome of missing one is that 50/55 is
     * absent from one more menu, so the build goes on and the warning is reported.
     */
    static void newLists() {
        Set<String> knownInMethods = Set.of("FrameRateCaps.menu", "FrameRateCaps.rates", "FrameRateCaps.targetMenu");
        Set<String> knownFields = Set.of("Prefs.PACE_CAPS", "Recommend.PACE");
        for (ClassNode c : classes.values()) {
            if (!c.name.startsWith("dev/")) continue;
            String simple = c.name.substring(c.name.lastIndexOf('/') + 1);
            for (MethodNode m : c.methods) {
                for (AbstractInsnNode i : m.instructions) {
                    boolean ints = i instanceof IntInsnNode n && n.getOpcode() == NEWARRAY && n.operand == T_INT;
                    boolean strings = i instanceof TypeInsnNode t && t.getOpcode() == ANEWARRAY && t.desc.equals("java/lang/String");
                    if (!ints && !strings) continue;
                    List<String> values = new ArrayList<>();
                    AbstractInsnNode at = next(i);
                    while (at != null && at.getOpcode() == DUP) {
                        AbstractInsnNode value = next(next(at));
                        AbstractInsnNode store = next(value);
                        if (store == null || store.getOpcode() != (ints ? IASTORE : AASTORE) || constant(value) == null) break;
                        values.add(constant(value));
                        at = next(store);
                    }
                    if (!values.contains("45") || !values.contains("40")) continue;
                    if (c.name.startsWith(APP) && knownInMethods.contains(simple + "." + m.name.replace(KEPT, ""))) continue;
                    if (c.name.startsWith(APP) && at instanceof FieldInsnNode f && knownFields.contains(simple + "." + f.name)) continue;
                    warnings.add("a new list of frame rates " + values + " appeared in " + c.name + "." + m.name + ": if 55 and 50 are missing from a frame limit menu, this may be why (it can also be a harmless table)");
                }
            }
        }
    }

    static AbstractInsnNode next(AbstractInsnNode i) {
        if (i == null) return null;
        AbstractInsnNode n = i.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();   // labels, line numbers, frames
        return n;
    }

    static String constant(AbstractInsnNode i) {
        if (i == null) return null;
        int op = i.getOpcode();
        if (op >= ICONST_M1 && op <= ICONST_5) return String.valueOf(op - ICONST_0);
        if (op == BIPUSH || op == SIPUSH) return String.valueOf(((IntInsnNode) i).operand);
        if (i instanceof LdcInsnNode l && (l.cst instanceof Integer || l.cst instanceof String)) return l.cst.toString();
        return null;
    }
}
