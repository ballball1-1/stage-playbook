#!/usr/bin/env ruby

require "json"
require "yaml"

CONFIG_PATH = File.expand_path("../workflow-stage-config.yaml", __dir__)
CONFIG_DIR = File.dirname(CONFIG_PATH)
TERMINALS = %w[done halt].freeze

def check(condition, message)
  raise ArgumentError, message unless condition
end

def skill_specs(track)
  methods = track.fetch("methods", [])
  check(methods.is_a?(Array) && methods.all? { |method| method.is_a?(Hash) },
        "methods must be an array of objects")
  [track, *methods]
end

def validate_config(config)
  check(config.fetch("version") == 1, "unsupported config version")
  stages = config.fetch("stages")
  stages.each do |name, stage|
    tracks = stage.fetch("tracks")
    ids = tracks.map { |track| track.fetch("id") }
    check(ids.uniq == ids, "#{name}: duplicate track ID")
    tracks.flat_map { |track| skill_specs(track) }.each do |spec|
      condition = spec.fetch("when")
      check(condition.is_a?(String) && condition.match?(/\A[a-z][a-z0-9_]*\z/), "#{name}: invalid track trigger")
      reference = spec.fetch("skill")
      check(reference.is_a?(String) && reference.match?(%r{\A[a-z0-9-]+/[a-z0-9-]+\z}), "#{name}: invalid skill reference")
    end
  end
  bindings = config.fetch("skill_bindings", {})
  check(bindings.is_a?(Hash), "skill_bindings must be an object")
  specs = stages.values.flat_map { |stage| stage.fetch("tracks") }.flat_map { |track| skill_specs(track) }
  bindings.each_key do |reference|
    check(specs.any? { |spec| spec.fetch("skill") == reference },
          "binding for unconfigured Skill: #{reference}")
    check_binding(bindings[reference], reference)
  end
  config.fetch("playbooks").each do |name, playbook|
    steps = playbook.fetch("steps")
    check(steps.uniq == steps && steps.last == "verify", "#{name}: invalid step sequence")
    check((steps & TERMINALS).empty?, "#{name}: reserved step name")
    triggers = playbook.fetch("triggers", {})
    check(triggers.is_a?(Hash), "#{name}: triggers must be an object")
    used_triggers = steps.flat_map do |step|
      tracks = stages[step]&.fetch("tracks") || []
      tracks.flat_map { |track| skill_specs(track).map { |spec| spec.fetch("when") } }
    end.uniq - ["always"]
    missing_triggers = used_triggers - triggers.keys
    check(missing_triggers.empty?, "#{name}: missing triggers: #{missing_triggers.join(', ')}")
    unknown_triggers = triggers.keys - used_triggers
    check(unknown_triggers.empty?, "#{name}: unused triggers: #{unknown_triggers.join(', ')}")
    triggers.each do |condition, labels|
      check(labels.is_a?(Array) && !labels.empty? && labels.all? { |label| label.is_a?(String) && !label.strip.empty? },
            "#{name}/#{condition}: expected a nonempty array of risk labels")
    end
    available = []
    steps.each do |step|
      stage = stages[step]
      if stage
        missing = stage.fetch("inputs") - available
        check(missing.empty?, "#{name}/#{step}: missing upstream producers: #{missing.join(', ')}")
      end
      output = stage ? stage.fetch("output") : playbook.fetch("produces").fetch(step)
      check(!available.include?(output), "#{name}: duplicate producer for #{output}")
      available << output
    end

    routes = playbook.fetch("on_verify")
    check(routes.keys.sort == stages.fetch("verify").fetch("outcomes").sort,
          "#{name}: verify routes must cover exactly the configured outcomes")
    check(routes["pass"] == "done" && routes["blocked"] == "halt",
          "#{name}: pass must route to done and blocked to halt")
    routes.each do |outcome, target|
      next if %w[pass blocked].include?(outcome)

      check(steps[0...-1].include?(target), "#{name}/#{outcome}: invalid rollback target #{target}")
    end
  end
end

def artifact(artifacts, name, fields)
  value = artifacts.fetch(name) { raise ArgumentError, "missing artifact: #{name}" }
  check(value.is_a?(Hash), "#{name}: expected an object")
  missing = fields.reject { |key| value.key?(key) && !value[key].nil? }
  check(missing.empty?, "#{name}: missing fields: #{missing.join(', ')}")
  value
end

def check_binding(path, reference)
  check(path.is_a?(String) && !path.strip.empty? && File.basename(path) == "SKILL.md",
        "expected a SKILL.md binding for #{reference}")
end

def resolve_calls(tracks, bindings)
  check(bindings.is_a?(Hash), "skill_bindings must be an object")
  tracks.map do |track|
    reference = track.fetch("skill")
    binding = bindings.fetch(reference) { raise ArgumentError, "missing SKILL.md binding: #{reference}" }
    check_binding(binding, reference)
    path = File.expand_path(binding, CONFIG_DIR)
    check(File.file?(path) && File.readable?(path),
          "unreadable SKILL.md for #{reference}: #{binding}")
    resolved = File.realpath(path)
    check(File.basename(resolved) == "SKILL.md", "invalid skill file for #{reference}")
    track.merge("invocation" => {
      "method" => "read_skill_file",
      "path" => resolved,
      "resource_dir" => File.dirname(resolved)
    })
  end
end

def execute(config, command, name, step, request)
  stages = config.fetch("stages")
  playbook = config.fetch("playbooks").fetch(name)
  steps = playbook.fetch("steps")
  index = steps.index(step)
  check(index, "#{name}: unknown step #{step}")
  check(request.is_a?(Hash), "request must be an object")
  artifacts = request.fetch("artifacts")
  check(artifacts.is_a?(Hash), "artifacts must be an object")

  requirements = stages.values.to_h { |stage| [stage.fetch("output"), stage.fetch("required_fields")] }
  requirements["brief"] = ["revision", *playbook.fetch("brief_fields")]
  requirements["candidate"] = ["revision"]
  stage = stages[step]
  # Scenario-specific steps consume the preceding handoff, if any.
  inputs = if stage
             stage.fetch("inputs")
           elsif index.zero?
             []
           else
             previous = steps[index - 1]
             stages.key?(previous) ? [stages.fetch(previous).fetch("output")] : [playbook.fetch("produces").fetch(previous)]
           end
  inputs.each { |input| artifact(artifacts, input, requirements.fetch(input, [])) }
  if artifacts.key?("brief") && inputs.include?("plan_record")
    brief = artifact(artifacts, "brief", requirements.fetch("brief"))
    check(artifacts.fetch("plan_record").fetch("brief_revision") == brief.fetch("revision"),
          "plan_record: stale brief revision")
  end

  output = stage ? stage.fetch("output") : playbook.fetch("produces").fetch(step)
  if command == "enter"
    risks = request.fetch("risks", [])
    check(risks.is_a?(Array), "risks must be an array")
    triggers = playbook.fetch("triggers", {})
    selected = lambda do |spec|
      condition = spec.fetch("when")
      condition == "always" || (risks & triggers.fetch(condition)).any?
    end
    overrides = request.fetch("skill_bindings", {})
    check(overrides.is_a?(Hash), "request skill_bindings must be an object")
    bindings = config.fetch("skill_bindings", {}).merge(overrides)
    calls = (stage&.fetch("tracks") || []).each_with_object([]) do |track, calls|
      methods = track.fetch("methods", []).select(&selected)
      next unless selected.call(track) || !methods.empty?

      call = resolve_calls([track.reject { |key, _| key == "methods" }], bindings).first
      call["methods"] = resolve_calls(methods, bindings) unless methods.empty?
      calls << call
    end
    return { step: step, inputs: inputs, output: output, tracks: calls,
             merge: stage&.fetch("merge"), exit: stage&.fetch("exit") }
  end

  record = artifact(artifacts, output, requirements.fetch(output, []))
  if step == "plan"
    check(record.fetch("brief_revision") == artifacts.fetch("brief").fetch("revision"),
          "plan_record: stale brief revision")
  elsif step == "verify"
    check(record.fetch("candidate_revision") == artifacts.fetch("candidate").fetch("revision"),
          "verification_record: stale candidate revision")
    verdict = record.fetch("verdict")
    target = playbook.fetch("on_verify").fetch(verdict) { raise ArgumentError, "unknown verdict: #{verdict}" }
    # A rollback invalidates the target output and every downstream handoff.
    invalidated = if TERMINALS.include?(target)
                    []
                  else
                    steps.drop(steps.index(target)).map do |affected|
                      stages[affected]&.fetch("output") || playbook.fetch("produces").fetch(affected)
                    end
                  end
    return { step: step, verdict: verdict, next: target, invalidate: invalidated }
  end
  { step: step, next: steps.fetch(index + 1), invalidate: [] }
end

begin
  config = YAML.safe_load(File.read(CONFIG_PATH))
  validate_config(config)
  command, name, step = ARGV
  result = case command
           when "validate"
             { playbooks: config.fetch("playbooks").keys }
           when "validate-skills"
             tracks = config.fetch("stages").values.flat_map { |stage| stage.fetch("tracks") }
             specs = tracks.flat_map { |track| skill_specs(track) }
             calls = resolve_calls(specs.uniq { |spec| spec.fetch("skill") },
                                   config.fetch("skill_bindings", {}))
             { skills: calls.to_h { |call| [call.fetch("skill"), call.fetch("invocation").fetch("path")] } }
           when "enter", "finish"
             execute(config, command, name, step, JSON.parse($stdin.read))
           else
             raise ArgumentError, "usage: workflow_stage.rb validate | validate-skills | enter PLAYBOOK STEP | finish PLAYBOOK STEP"
           end
  puts JSON.generate({ ok: true }.merge(result))
rescue ArgumentError, KeyError, TypeError, SystemCallError, JSON::ParserError, Psych::Exception => error
  warn JSON.generate(ok: false, error: error.message)
  exit 1
end
