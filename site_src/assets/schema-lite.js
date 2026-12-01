/* A focused JSON Schema validator, enough for scenario.schema.json.
 *
 * The contribution wizard validates a real contribution against the project's
 * real schema, in the browser, with no network call and no dependency. Rather
 * than ship a general-purpose validator, this implements exactly the keywords
 * the scenario schema uses, and fails loudly on any keyword it does not know,
 * so the schema can never quietly outgrow it.
 *
 * Runs unchanged in a browser and in Node, so the same code the contributor
 * uses is the code the test suite exercises.
 */
(function (root) {
  "use strict";

  var KNOWN = [
    "$schema", "$id", "$defs", "$ref", "title", "description",
    "type", "required", "properties", "additionalProperties",
    "minLength", "pattern", "enum", "items", "minItems", "uniqueItems",
    "minProperties", "format"
  ];

  function typeOf(value) {
    if (value === null) return "null";
    if (Array.isArray(value)) return "array";
    if (typeof value === "number") {
      return Number.isInteger(value) ? "integer" : "number";
    }
    return typeof value === "object" ? "object" : typeof value;
  }

  function matchesType(value, expected) {
    var types = Array.isArray(expected) ? expected : [expected];
    var actual = typeOf(value);
    return types.some(function (t) {
      if (t === "number") return actual === "number" || actual === "integer";
      return t === actual;
    });
  }

  function resolve(schema, root) {
    if (!schema || !schema.$ref) return schema;
    var path = schema.$ref.replace(/^#\//, "").split("/");
    var node = root;
    for (var i = 0; i < path.length; i += 1) {
      node = node[decodeURIComponent(path[i])];
      if (node === undefined) return {};
    }
    return node;
  }

  function unknownKeywords(schema) {
    return Object.keys(schema).filter(function (key) {
      return KNOWN.indexOf(key) === -1;
    });
  }

  function validate(value, schema, rootSchema, path, errors) {
    schema = resolve(schema, rootSchema);
    if (!schema || typeof schema !== "object") return errors;

    var unknown = unknownKeywords(schema);
    if (unknown.length) {
      errors.push({
        path: path,
        message:
          "this validator does not implement: " + unknown.join(", ") +
          ". Update assets/schema-lite.js before using it."
      });
    }

    if (schema.type && !matchesType(value, schema.type)) {
      errors.push({
        path: path,
        message: "expected " + [].concat(schema.type).join(" or ") +
          ", got " + typeOf(value)
      });
      return errors;
    }

    if (schema.enum && schema.enum.indexOf(value) === -1) {
      errors.push({
        path: path,
        message: "must be one of: " + schema.enum.join(", ")
      });
    }

    if (typeof value === "string") {
      if (typeof schema.minLength === "number" && value.length < schema.minLength) {
        errors.push({ path: path, message: "must not be empty" });
      }
      if (schema.pattern && !new RegExp(schema.pattern).test(value)) {
        errors.push({
          path: path,
          message: "does not match the required format " + schema.pattern
        });
      }
    }

    if (Array.isArray(value)) {
      if (typeof schema.minItems === "number" && value.length < schema.minItems) {
        errors.push({
          path: path,
          message: "needs at least " + schema.minItems + " item(s)"
        });
      }
      if (schema.uniqueItems) {
        var seen = value.map(function (v) { return JSON.stringify(v); });
        if (new Set(seen).size !== seen.length) {
          errors.push({ path: path, message: "items must be unique" });
        }
      }
      if (schema.items) {
        value.forEach(function (item, index) {
          validate(item, schema.items, rootSchema, path + "[" + index + "]", errors);
        });
      }
    }

    if (value && typeOf(value) === "object") {
      var properties = schema.properties || {};
      (schema.required || []).forEach(function (name) {
        if (!Object.prototype.hasOwnProperty.call(value, name)) {
          errors.push({
            path: path ? path + "." + name : name,
            message: "is required"
          });
        }
      });
      if (typeof schema.minProperties === "number" &&
          Object.keys(value).length < schema.minProperties) {
        errors.push({
          path: path,
          message: "needs at least " + schema.minProperties + " entr(y/ies)"
        });
      }
      Object.keys(value).forEach(function (name) {
        var child = path ? path + "." + name : name;
        if (Object.prototype.hasOwnProperty.call(properties, name)) {
          validate(value[name], properties[name], rootSchema, child, errors);
        } else if (schema.additionalProperties === false) {
          errors.push({ path: child, message: "is not a field this schema allows" });
        } else if (schema.additionalProperties &&
                   typeof schema.additionalProperties === "object") {
          validate(value[name], schema.additionalProperties, rootSchema, child, errors);
        }
      });
    }

    return errors;
  }

  var api = {
    validate: function (value, schema) {
      return validate(value, schema, schema, "", []);
    },
    typeOf: typeOf
  };

  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  root.SchemaLite = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
